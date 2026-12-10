"""Sorts run in the background: the page hands over a list of files and gets a job back straight away.

One worker thread takes the jobs in order (sorts already wait for each other through Service.lock), so a long
copy across disks never ties up the web page or a reverse proxy's time limit. Each job reports its progress and
the result of every file as it goes; the last finished jobs are kept in /config/jobs.json so a restart still
shows them. A job still waiting or running when the app stops is shown as interrupted: what it already sorted
is in History, the rest is simply still in its folder.
"""
from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from pathlib import Path

KEEP = 50  # finished jobs kept for the Jobs tab


class Jobs:
    def __init__(self, service):
        self.svc = service
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._queue: queue.Queue[str] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._load()

    @property
    def path(self) -> Path:
        return Path(self.svc.settings.config_dir) / "jobs.json"

    # ------------------------------------------------------------- public
    def submit(self, jobs: list[dict], mode: str | None = None, title: str | None = None) -> dict:
        from .config import VALID_MODES
        if not jobs:
            raise ValueError("Nothing to sort.")
        if mode and mode not in VALID_MODES:
            raise ValueError(f"mode must be one of {VALID_MODES}")
        jid = uuid.uuid4().hex[:12]
        names = [Path(j.get("path", "")).name for j in jobs]
        job = {"id": jid, "kind": "sort", "title": title or (names[0] if len(names) == 1 else f"Sort {len(names)} files"),
               "mode": mode or self.svc.settings.mode, "state": "queued", "created": time.time(), "started": None,
               "finished": None, "total": len(jobs), "done": 0, "current": None, "cancel": False,
               "counts": {"done": 0, "skipped": 0, "error": 0}, "results": [None] * len(jobs), "_jobs": jobs}
        with self._lock:
            self._jobs[jid] = job
        self._queue.put(jid)
        self._start()
        return self.get(jid)

    def submit_extract(self, folder: str) -> dict:
        """Unpack a compressed release in the background (see extract.py)."""
        jid = uuid.uuid4().hex[:12]
        job = {"id": jid, "kind": "extract", "title": f"Extract {Path(folder).name}", "mode": "extract",
               "folder": folder, "state": "queued", "created": time.time(), "started": None, "finished": None,
               "total": 1, "done": 0, "current": None, "cancel": False, "counts": {"done": 0, "skipped": 0, "error": 0},
               "results": [None]}
        with self._lock:
            self._jobs[jid] = job
        self._queue.put(jid)
        self._start()
        return self.get(jid)

    def get(self, jid: str, results: bool = True) -> dict | None:
        with self._lock:
            job = self._jobs.get(jid)
            if not job:
                return None
            out = {k: v for k, v in job.items() if not k.startswith("_") and (results or k != "results")}
            out["counts"] = dict(job["counts"])
            if results:
                out["results"] = list(job["results"])
            return out

    def list(self) -> list[dict]:
        with self._lock:
            ids = sorted(self._jobs, key=lambda i: self._jobs[i]["created"], reverse=True)
        return [self.get(i, results=False) for i in ids]

    def active(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j["state"] in ("queued", "running"))

    def cancel(self, jid: str) -> dict | None:
        """Stop after the file in hand (a file is never left half moved)."""
        with self._lock:
            job = self._jobs.get(jid)
            if job and job["state"] in ("queued", "running"):
                job["cancel"] = True
        return self.get(jid, results=False)

    def clear(self) -> int:
        """Forget finished jobs (History keeps the record of what was sorted)."""
        with self._lock:
            gone = [i for i, j in self._jobs.items() if j["state"] not in ("queued", "running")]
            for i in gone:
                del self._jobs[i]
        self._save()
        return len(gone)

    # ------------------------------------------------------------- worker
    def _start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, name="sort-jobs", daemon=True)
            self._thread.start()

    def _loop(self):
        while True:
            try:
                jid = self._queue.get(timeout=5)
            except queue.Empty:
                with self._lock:
                    if self._queue.empty():
                        self._thread = None
                        return
                continue
            try:
                self._run(jid)
            except Exception as e:  # never let the worker die with jobs still queued
                self._finish(jid, "failed", str(e))

    def _run(self, jid: str):
        with self._lock:
            job = self._jobs.get(jid)
            if not job:
                return
            if job["cancel"]:
                job["state"], job["finished"] = "cancelled", time.time()
                self._save_locked()
                return
            job["state"], job["started"] = "running", time.time()
            self._save_locked()  # if the app stops now, the job shows as interrupted after the restart
            if job["kind"] == "extract":
                job["current"] = Path(job["folder"]).name
            else:
                jobs, mode = job["_jobs"], job["mode"]
        if job["kind"] == "extract":
            return self._run_extract(job)
        for n, spec in enumerate(jobs):
            with self._lock:
                if job["cancel"]:
                    break
                job["current"] = Path(spec.get("path", "")).name
            res = self.svc.execute([spec], mode)[0]
            res.setdefault("source", spec.get("path"))
            with self._lock:
                job["results"][n] = res
                job["done"] = n + 1
                st = res.get("status")
                job["counts"][st if st in job["counts"] else "error"] += 1
        self._finish(jid, "cancelled" if job["cancel"] and job["done"] < job["total"] else "done")

    def _run_extract(self, job: dict):
        from .extract import ExtractError, extract
        try:
            self.svc.check_path(job["folder"])
            out = extract(job["folder"])
            res = {"status": "done", "title": f"Extracted {len(out['files'])} file(s) with {out['tool']}",
                   "source": out["archive"], "target": job["folder"], "files": out["files"], "warnings": []}
        except (ExtractError, PermissionError, FileNotFoundError) as e:
            res = {"status": "error", "title": job["title"], "source": job["folder"], "warnings": [str(e)]}
        with self._lock:
            job["results"][0], job["done"] = res, 1
            job["counts"][res["status"]] += 1
        self._finish(job["id"], "done" if res["status"] == "done" else "failed", None if res["status"] == "done"
                     else res["warnings"][0])

    def _finish(self, jid: str, state: str, error: str | None = None):
        with self._lock:
            job = self._jobs.get(jid)
            if not job:
                return
            job.update(state=state, finished=time.time(), current=None)
            if error:
                job["error"] = error
            self._save_locked()

    # ------------------------------------------------------------- storage
    def _save(self):
        with self._lock:
            self._save_locked()

    def _save_locked(self):
        from .organizer import write_atomic
        done = [j for j in self._jobs.values() if j["state"] != "queued"]
        done.sort(key=lambda j: j["created"], reverse=True)
        for old in done[KEEP:]:
            del self._jobs[old["id"]]
        keep = [{k: v for k, v in j.items() if not k.startswith("_")} for j in done[:KEEP]]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(self.path, json.dumps(keep))
        except OSError:
            pass  # the Jobs tab is a convenience; History is the real record

    def _load(self):
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for j in saved if isinstance(saved, list) else []:
            if j.get("state") in ("queued", "running"):
                j["state"] = "interrupted"
            self._jobs[j["id"]] = j
