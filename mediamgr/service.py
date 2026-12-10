"""Glue shared by the web API and the command line."""
from __future__ import annotations

from pathlib import Path

from .config import Settings, load_settings
from .matcher import AUTO_THRESHOLD, best_match, make_job
from .organizer import Organizer, PlanError
from .providers import Providers, ProviderError
from .providers.local import find_local
from .scanner import scan


class Service:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or load_settings()
        self.providers = Providers(self.settings)
        self.organizer = Organizer(self.settings, self.providers)

    def reload(self):
        self.providers.reset()

    # Paths the UI may look at: the configured source folders and the two libraries.
    def roots(self) -> list[Path]:
        dirs = [*self.settings.source_dirs, self.settings.movies_dir, self.settings.tv_dir]
        return [Path(d).resolve() for d in dirs if d]

    def check_path(self, path: str) -> Path:
        p = Path(path).resolve()
        if not any(p == r or p.is_relative_to(r) for r in self.roots()):
            raise PermissionError(f"{path} is outside the configured folders")
        if not p.exists():
            raise FileNotFoundError(path)
        return p

    def scan_and_match(self, path: str, auto: bool = True, recursive: bool = True) -> dict:
        root = self.check_path(path)
        result = scan(root, self.settings.min_video_mb, recursive=recursive)
        cache: dict[tuple, tuple] = {}
        items = []
        errors = set()
        roots = self.roots()
        libraries = [Path(d).resolve() for d in (self.settings.movies_dir, self.settings.tv_dir) if d]
        for item in result["items"]:
            d = item.to_dict()
            d.update(match=None, confidence=0.0, candidates=[], error=None)
            p = Path(item.path).resolve()
            local = find_local(p, item.guess.kind, roots)
            d["local"] = local.to_dict() if local else None
            d["in_library"] = any(p.is_relative_to(lib) for lib in libraries)
            if local and d["in_library"]:
                # Already sorted: show the data that is there. Change can still look it up online and overwrite it.
                d.update(match=local.to_dict(), confidence=1.0)
            elif auto:
                g = item.guess
                key = (g.kind, g.title.lower(), g.year)
                try:
                    if key not in cache:
                        cache[key] = best_match(item, self.providers)
                    m, conf, ranked = cache[key]
                    d.update(match=m.to_dict() if m else None, confidence=conf,
                             candidates=[x.to_dict() for x in ranked[:6]])
                except ProviderError as e:
                    d["error"] = str(e)
                    errors.add(str(e))
            items.append(d)
        return {"path": str(root), "items": items, "archives": result["archives"], "errors": sorted(errors),
                "auto_threshold": AUTO_THRESHOLD}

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
                self.check_path(job["path"])
                plan = self.organizer.plan(job)
                out.append(self.organizer.execute(plan, mode))
            except (PlanError, ProviderError, PermissionError, FileNotFoundError, KeyError) as e:
                out.append({"status": "error", "source": job.get("path"), "warnings": [str(e)]})
        return out


__all__ = ["Service", "make_job"]
