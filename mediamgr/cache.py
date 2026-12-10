"""The app's own memory of scans, kept in /config/cache.db (SQLite), never in the media folders.

- files: per video (path + size + modification time) the match, score, candidates, your edits (Change, Edit
  numbering) and whether it was ticked. A file that changed or moved simply misses the cache.
- kv: site search answers and video details, so a rescan or a reload needs no network or disk reads.
- folders: which folders were scanned, so opening one again shows its results straight away.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SEARCH_TTL = 3 * 86400  # site answers older than this are asked again


class Cache:
    def __init__(self, config_dir: str):
        self.path = Path(config_dir) / "cache.db"
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None

    def _conn(self) -> sqlite3.Connection:
        if self._db is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, data TEXT, updated REAL);
                CREATE TABLE IF NOT EXISTS kv (ns TEXT, key TEXT, value TEXT, updated REAL, PRIMARY KEY (ns, key));
                CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY, recursive INTEGER, updated REAL);
            """)
        return self._db

    def _run(self, sql, args=()):
        with self._lock:
            return self._conn().execute(sql, args).fetchall()

    # ------------------------------------------------------------------ files
    @staticmethod
    def _stamp(path: str) -> tuple[int, int] | None:
        try:
            st = Path(path).stat()
            return st.st_size, st.st_mtime_ns
        except OSError:
            return None

    def get_file(self, path: str) -> dict | None:
        stamp = self._stamp(path)
        rows = self._run("SELECT size, mtime, data FROM files WHERE path=?", (path,))
        if not rows or not stamp or (rows[0][0], rows[0][1]) != stamp:
            return None
        self._run("UPDATE files SET updated=? WHERE path=?", (time.time(), path))  # in use: keep it
        return json.loads(rows[0][2])

    def put_file(self, path: str, data: dict, merge: bool = True):
        stamp = self._stamp(path)
        if not stamp:
            return
        if merge:
            old = self.get_file(path) or {}
            data = {**old, **data}
        self._run("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)", (path, *stamp, json.dumps(data), time.time()))

    def drop_file(self, path: str):
        self._run("DELETE FROM files WHERE path=?", (path,))

    # ---------------------------------------------------------------- folders
    def mark_scanned(self, path: str, recursive: bool):
        self._run("INSERT OR REPLACE INTO folders VALUES (?,?,?)", (path, int(recursive), time.time()))

    def scanned(self, path: str) -> dict | None:
        """Was this folder scanned, or a folder above it with Include subfolders on? Then its files are known."""
        rows = self._run("SELECT recursive, updated FROM folders WHERE path=?", (path,))
        if rows:
            return {"recursive": bool(rows[0][0]), "time": rows[0][1]}
        p = Path(path)
        for parent in p.parents:
            rows = self._run("SELECT recursive, updated FROM folders WHERE path=?", (str(parent),))
            if rows and rows[0][0]:
                return {"recursive": True, "time": rows[0][1], "via": str(parent)}
        return None

    # --------------------------------------------------------------------- kv
    def get(self, ns: str, key: str, ttl: float | None = None):
        rows = self._run("SELECT value, updated FROM kv WHERE ns=? AND key=?", (ns, key))
        if not rows or (ttl and time.time() - rows[0][1] > ttl):
            return None
        return json.loads(rows[0][0])

    def touch(self, ns: str, key: str):
        self._run("UPDATE kv SET updated=? WHERE ns=? AND key=?", (time.time(), ns, key))

    def put(self, ns: str, key: str, value):
        self._run("INSERT OR REPLACE INTO kv VALUES (?,?,?,?)", (ns, key, json.dumps(value), time.time()))

    # ------------------------------------------------------------------ admin
    def prune(self, days: int) -> dict:
        """Forget what was not used for `days` days (0 = keep forever), and every video whose file is gone."""
        out = {"expired": 0, "missing": 0}
        if days and days > 0:
            cutoff = time.time() - days * 86400
            for t in ("files", "kv", "folders"):
                out["expired"] += self._run(f"SELECT COUNT(*) FROM {t} WHERE updated < ?", (cutoff,))[0][0]
                self._run(f"DELETE FROM {t} WHERE updated < ?", (cutoff,))
        gone = [p for (p,) in self._run("SELECT path FROM files") if not Path(p).exists()]
        gone += [p for (p,) in self._run("SELECT path FROM folders") if not Path(p).exists()]
        for p in gone:
            self._run("DELETE FROM files WHERE path=?", (p,))
            self._run("DELETE FROM folders WHERE path=?", (p,))
        out["missing"] = len(gone)
        self._pruned = time.time()
        return out

    def prune_daily(self, days: int):
        if time.time() - getattr(self, "_pruned", 0) > 86400:
            self.prune(days)

    def clear(self) -> dict:
        counts = {t: self._run(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("files", "kv", "folders")}
        for t in counts:
            self._run(f"DELETE FROM {t}")
        self._run("VACUUM")
        return counts

    def stats(self) -> dict:
        out = {t: self._run(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("files", "kv", "folders")}
        out["bytes"] = self.path.stat().st_size if self.path.exists() else 0
        return out
