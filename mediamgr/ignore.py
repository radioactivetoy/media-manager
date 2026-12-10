"""Files and folders you told the app to ignore: left out of scans, the folder tree, watch folders and health checks
until you return them. Kept in /config/ignored.json; nothing is changed in the media folders."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path


class Ignored:
    def __init__(self, config_dir: str):
        self.path = Path(config_dir) / "ignored.json"
        self._lock = threading.Lock()
        self._entries: list[dict] | None = None

    def entries(self) -> list[dict]:
        if self._entries is None:
            try:
                self._entries = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._entries = []
        return self._entries

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries(), indent=1), encoding="utf-8")

    def __call__(self, p: str | Path) -> bool:
        """Is this path ignored, itself or through a folder above it?"""
        if not self.entries():
            return False
        s = str(p)
        return any(s == e["path"] or s.startswith(e["path"].rstrip("/\\") + ("\\" if "\\" in e["path"] else "/"))
                   for e in self.entries())

    def add(self, paths: list[str]) -> int:
        with self._lock:
            have = {e["path"] for e in self.entries()}
            new = [str(Path(p)) for p in paths if str(Path(p)) not in have]
            for p in new:
                self.entries().append({"path": p, "folder": Path(p).is_dir(), "time": time.time()})
            self._save()
            return len(new)

    def remove(self, paths: list[str]) -> int:
        with self._lock:
            drop = {str(Path(p)) for p in paths}
            before = len(self.entries())
            self._entries = [e for e in self.entries() if e["path"] not in drop]
            self._save()
            return before - len(self._entries)

    def under(self, root: str | Path) -> list[dict]:
        """Ignored entries inside this folder (or the folder itself), with whether they still exist."""
        r = str(root).rstrip("/\\")
        out = []
        for e in self.entries():
            p = e["path"]
            if p == r or p.startswith(r + "/") or p.startswith(r + "\\"):
                out.append({**e, "name": Path(p).name, "exists": Path(p).exists()})
        return sorted(out, key=lambda e: e["path"].lower())
