"""Glue shared by the web API and the command line."""
from __future__ import annotations

import threading
from pathlib import Path

from .cache import Cache
from .config import Settings, load_settings
from .matcher import AUTO_THRESHOLD, best_match, make_job
from .organizer import Organizer, PlanError
from .providers import Providers, ProviderError
from .providers.local import find_local
from .scanner import scan


class Service:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or load_settings()
        # One sort, undo or repair at a time: the page, the automatic worker and the CLI share the library and
        # the history file, and two of them moving the same file at once would lose track of it.
        self.lock = threading.RLock()
        self.found: dict = {}  # last feed search: result number -> release (the browser grabs by number)
        self.cache = Cache(self.settings.config_dir)
        from .ignore import Ignored
        self.ignored = Ignored(self.settings.config_dir)
        self.providers = Providers(self.settings, self.cache)
        self.organizer = Organizer(self.settings, self.providers)
        from .auto import AutoSorter
        self.auto = AutoSorter(self)
        from .health import Health
        self.health = Health(self)
        from .jobs import Jobs
        self.jobs = Jobs(self)

    def reload(self):
        self.providers.reset()

    # Paths the UI may look at: the configured source folders and the two libraries.
    def roots(self) -> list[Path]:
        return [Path(d).resolve() for d in self.settings.dirs() if d]

    def check_path(self, path: str) -> Path:
        p = Path(path).resolve()
        if not any(p == r or p.is_relative_to(r) for r in self.roots()):
            raise PermissionError(f"{path} is outside the configured folders")
        if not p.exists():
            raise FileNotFoundError(path)
        return p

    def scan_and_match(self, path: str, auto: bool = True, recursive: bool = True, refresh: bool = False,
                       forget: bool = False) -> dict:
        """Find the videos and match them. What was matched or decided before comes from the cache (unless the file
        changed); refresh=True looks up again online but keeps what you picked or edited yourself."""
        root = self.check_path(path)
        self.cache.prune_daily(self.settings.cache_days)
        result = scan(root, self.settings.min_video_mb, recursive=recursive, ignore=self.ignored)
        cache: dict[tuple, tuple] = {}
        items = []
        errors = set()
        roots = self.roots()
        libraries = [Path(d).resolve() for d in self.settings.dirs("movies") + self.settings.dirs("tv")]
        for item in result["items"]:
            d = item.to_dict()
            d.update(match=None, confidence=0.0, candidates=[], error=None)
            p = Path(item.path).resolve()
            local = find_local(p, item.guess.kind, roots)
            d["local"] = local.to_dict() if local else None
            d["in_library"] = any(p.is_relative_to(lib) for lib in libraries)
            cached = None if forget else self.cache.get_file(item.path)
            if cached and (cached.get("user") or not refresh) and "match" in cached:
                d.update({k: cached[k] for k in ("match", "confidence", "candidates", "overrides", "selected", "user")
                          if k in cached}, cached=True)
                items.append(d)
                continue
            if local and d["in_library"]:
                # Already sorted: show the data that is there. Change can still look it up online and overwrite it.
                d.update(match=local.to_dict(), confidence=1.0)
            elif auto:
                g = item.guess
                key = (g.kind, g.title.lower(), g.year, tuple(tuple(q) for q in g.queries))
                try:
                    if key not in cache:
                        cache[key] = best_match(item, self.providers)
                    m, conf, ranked = cache[key]
                    d.update(match=m.to_dict() if m else None, confidence=conf,
                             candidates=[x.to_dict() for x in ranked[:6]])
                    self.cache.put_file(item.path, {"match": d["match"], "confidence": conf,
                                                    "candidates": d["candidates"], "user": False}, merge=False)
                except ProviderError as e:
                    d["error"] = str(e)
                    errors.add(str(e))
            items.append(d)
        if auto:
            self.cache.mark_scanned(str(root), recursive)
        return {"path": str(root), "items": items, "archives": result["archives"], "errors": sorted(errors),
                "ignored": self.ignored.under(root),
                "auto_threshold": AUTO_THRESHOLD}

    def rematch(self, paths: list[str]) -> list[dict]:
        """Look these files up again from scratch (your earlier pick for them is dropped)."""
        out = []
        for p in paths:
            res = self.scan_and_match(p, auto=True, recursive=False, refresh=True, forget=True)
            out.extend(res["items"])
        return out

    def plan(self, jobs: list[dict]) -> list[dict]:
        out = []
        for job in jobs:
            try:
                self.check_path(job["path"])
                out.append({"ok": True, **self.organizer.plan(job).to_dict()})
            except (PlanError, ProviderError, PermissionError, FileNotFoundError, KeyError) as e:
                out.append({"ok": False, "source": job.get("path"), "error": str(e)})
        return out

    def execute(self, jobs: list[dict], mode: str | None = None) -> list[dict]:
        out = []
        for job in jobs:
            try:
                with self.lock:
                    self.check_path(job["path"])  # inside the lock: another sort may just have moved it
                    plan = self.organizer.plan(job)
                    res = self.organizer.execute(plan, mode)
                if res.get("status") == "done":
                    self.cache.drop_file(job["path"])  # sorted: the cached match is done with
                out.append(res)
            except (PlanError, ProviderError, PermissionError, FileNotFoundError, KeyError) as e:
                out.append({"status": "error", "source": job.get("path"), "warnings": [str(e)]})
        return out

    def undo(self, entry_id: str) -> dict:
        with self.lock:
            return self.organizer.undo(entry_id)

    def remember(self, states: list[dict]) -> int:
        """Keep what the user decided in the page (a picked match, numbering, ticks) for the next visit."""
        n = 0
        for st in states:
            path = st.get("path")
            if not path:
                continue
            self.check_path(path)
            data = {k: st[k] for k in ("match", "confidence", "overrides", "selected") if k in st}
            if "match" in st:
                data["user"] = True
            self.cache.put_file(path, data)
            n += 1
        return n

    def media(self, path: str) -> dict:
        from .mediainfo import probe
        p = self.check_path(path)
        st = p.stat()
        key = f"{p}|{st.st_size}|{st.st_mtime_ns}"
        info = self.cache.get("mediainfo", key)
        if info is not None:
            self.cache.touch("mediainfo", key)
        else:
            info = probe(p)
            if not str(info.get("error", "")).startswith("No video reader"):
                self.cache.put("mediainfo", key, info)
        return info


__all__ = ["Service", "make_job"]
