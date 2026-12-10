"""Sorting without you: watch folders (per folder, optional) and torrents carrying your tag.

Only what matches with at least `auto_min_score` is sorted; everything else is left where it is and listed in
History under "Waiting for you". Each run is written to /config/auto.jsonl.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .matcher import make_job
from .organizer import write_atomic
from .torrents import TorrentError, client_for

SETTLE_SECONDS = 120  # a file still being written (or copied) is left for the next run
LOG_KEEP = 300


class AutoSorter:
    def __init__(self, service):
        self.svc = service
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.last_run: float | None = None
        self.transport = None  # tests hand in a fake torrent client here

    @property
    def s(self):
        return self.svc.settings

    @property
    def log_path(self) -> Path:
        return Path(self.s.config_dir) / "auto.jsonl"

    def enabled(self) -> bool:
        return any(f.get("watch") for f in self.s.folder_list()) or bool(self.s.torrent_client)

    # ---------------------------------------------------------------- worker
    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, name="auto-sort", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(30):
            every = max(1, int(self.s.watch_minutes or 5)) * 60
            if self.enabled() and (self.last_run is None or time.time() - self.last_run >= every):
                try:
                    self.run_once()
                except Exception as e:  # never let the worker die; the next run tries again
                    self._log({"source": "worker", "kind": "error", "error": str(e)})

    # ------------------------------------------------------------------- runs
    def run_once(self, now: float | None = None) -> list[dict]:
        if not self._lock.acquire(blocking=False):
            return []  # a run is already going
        try:
            self.last_run = time.time()
            out = []
            for f in self.s.folder_list():
                if f.get("watch") and f["kind"] == "unsorted" and Path(f["path"]).is_dir():
                    out.append(self._watch(f, now))
            if self.s.torrent_client:
                out.extend(self._torrents())
            out = [r for r in out if r]
            for r in out:
                self._log(r)
            return out
        finally:
            self._lock.release()

    def _library(self, kind: str) -> str | None:
        pick = self.s.auto_movies_to if kind == "movie" else self.s.auto_tv_to
        return self.s.find_folder(pick, "movies" if kind == "movie" else "tv") if pick else None

    def _sort_path(self, path: str, mode: str, now: float | None = None, settle: bool = True) -> dict:
        """Look up everything under path and sort what is sure enough. Returns counts and what needs you."""
        now = now or time.time()
        res = self.svc.scan_and_match(path, auto=True, recursive=True)
        sorted_, waiting, errors = [], [], list(res["errors"])
        for a in res["archives"]:
            waiting.append({"path": a["folder"], "name": Path(a["folder"]).name, "why": "compressed: extract it first"})
        for it in res["items"]:
            p = Path(it["path"])
            if it["in_library"]:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            key = f"{p}|{st.st_size}|{st.st_mtime_ns}"
            if self.svc.cache.get("auto", key):
                continue  # dealt with in an earlier run (a hardlinked or copied original stays behind)
            if settle and now - st.st_mtime < SETTLE_SECONDS:
                continue
            m = it["match"]
            min_score = self.s.auto_min_score / 100
            if not m or it["confidence"] < min_score:
                why = it.get("error") or ("no match found" if not m else
                                          f"match score {it['confidence']:.0%} is below {min_score:.0%}")
                waiting.append({"path": it["path"], "name": it["name"], "why": why,
                                "match": m and m.get("title")})
                continue
            job = make_job(it, m, it.get("overrides") or {})
            lib = self._library(m["kind"])
            if lib:
                job["library"] = lib
            out = self.svc.execute([job], mode)[0]
            if out["status"] == "done":
                sorted_.append({"path": it["path"], "title": out["title"], "target": out["target"], "id": out["id"]})
                self.svc.cache.put("auto", key, {"status": "sorted", "id": out["id"]})
            else:
                why = "; ".join(out.get("warnings") or []) or out["status"]
                waiting.append({"path": it["path"], "name": it["name"], "why": why, "match": m.get("title")})
        return {"sorted": sorted_, "waiting": waiting, "errors": errors}

    def _watch(self, folder: dict, now: float | None) -> dict | None:
        r = self._sort_path(folder["path"], self.s.auto_mode or self.s.mode, now)
        if not (r["sorted"] or r["waiting"] or r["errors"]):
            return None
        return {"source": folder["name"], "kind": "watch", **r}

    def _torrents(self) -> list[dict]:
        out = []
        try:
            client = client_for(self.s, self.transport)
            torrents = client.done_with_tag(self.s.torrent_tag)
        except TorrentError as e:
            return [{"source": self.s.torrent_client, "kind": "torrent", "error": str(e), "sorted": [], "waiting": [],
                     "errors": [str(e)]}]
        for t in torrents:
            path = map_path(t["path"], self.s.torrent_path_map)
            entry = {"source": t["name"], "kind": "torrent", "sorted": [], "waiting": [], "errors": []}
            try:
                self.svc.check_path(path)
            except (PermissionError, FileNotFoundError):
                entry["errors"].append(f"{path} is not inside any of your folders. Add its download folder in Settings, "
                                       "or set the path mapping if the client sees it under another path.")
                out.append(entry)
                continue
            r = self._sort_path(path, self.s.torrent_mode or "hardlink", settle=False)
            entry.update(r)
            done_tag = self.s.torrent_check_tag if (r["waiting"] or r["errors"]) else self.s.torrent_done_tag
            try:
                client.retag(t, remove=self.s.torrent_tag, add=done_tag)
                entry["tagged"] = done_tag
            except TorrentError as e:
                entry["errors"].append(str(e))
            out.append(entry)
        return out

    # ------------------------------------------------------------------- log
    def _log(self, entry: dict):
        entry = {"time": time.time(), **entry}
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        lines = self.log_path.read_text(encoding="utf-8").splitlines() if self.log_path.exists() else []
        lines = (lines + [json.dumps(entry)])[-LOG_KEEP:]
        write_atomic(self.log_path, "\n".join(lines) + "\n")

    def log(self, limit: int = 50) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(x) for x in self.log_path.read_text(encoding="utf-8").splitlines()[-limit:]][::-1]

    def waiting(self) -> list[dict]:
        """Files the automatic runs left for you that are still there."""
        seen, out = set(), []
        for e in self.log(LOG_KEEP):
            for w in e.get("waiting", []):
                if w["path"] not in seen and Path(w["path"]).exists():
                    seen.add(w["path"])
                    out.append({**w, "source": e["source"], "time": e["time"]})
        return out

    def status(self) -> dict:
        return {"enabled": self.enabled(), "last_run": self.last_run, "every_minutes": self.s.watch_minutes,
                "watching": [f["name"] for f in self.s.folder_list() if f.get("watch")],
                "torrent_client": self.s.torrent_client or None}


def map_path(path: str, mapping: str) -> str:
    """Client path -> container path, e.g. "/downloads=/media/incoming" (several separated by commas or lines)."""
    for pair in (mapping or "").replace("\n", ",").split(","):
        if "=" not in pair:
            continue
        a, b = (x.strip().rstrip("/") for x in pair.split("=", 1))
        if a and (path == a or path.startswith(a + "/")):
            return b + path[len(a):]
    return path
