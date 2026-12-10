"""After a move, remove the download folder it came from, but only when nothing of value is left in it.

Rules (cautious on purpose):
- Only folders inside an Unsorted folder, never the Unsorted folder itself and never anything in a library.
- Only folders named after what was sorted ("The.Matrix.1999.1080p-GRP" for The Matrix) or the usual folders
  inside a release (Season 1, CD1, Subs, Sample...). A generic folder such as "complete" or "Kids" is never
  removed, even when only leftovers are in it, because a download program or a person may expect it to be there.
- Only after a move. Hardlink and copy leave the original video behind, so the folder keeps a video and stays.
- A folder goes only if EVERY file left in it (and below it) is known release junk: .nfo/.txt/.sfv/.srr/.url/.exe
  and similar, small pictures (screens, covers), Thumbs.db/.DS_Store, and sample videos. Anything else (another
  video, a subtitle that was not taken, a RAR set, a .part file still downloading, your own files) keeps it.
- Removed files are not deleted outright: they are moved to /config/backup with the sort's History entry, so
  Undo brings the whole folder back. Then the parent folder is checked the same way (Show/Season 1 -> Show).
"""
from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path

from .scanner import SUB_EXTS, VIDEO_EXTS, is_sample

JUNK_EXTS = {".nfo", ".txt", ".sfv", ".srr", ".srs", ".url", ".lnk", ".website", ".exe", ".md5", ".sha1", ".sha256",
             ".par2", ".log", ".diz", ".htm", ".html", ".torrent"}
JUNK_NAMES = {"thumbs.db", "desktop.ini", ".ds_store", "ehthumbs.db"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
MAX_JUNK_IMAGE = 5 * 1024 * 1024  # covers and screenshots; a bigger picture may be something you want
MAX_JUNK_TOTAL = 2 * 1024 ** 3  # safety net: never sweep away more than 2 GB of "junk" from one folder


INNER_RE = re.compile(r"^((season|series|staffel|temporada|saison|stagione)[ ._-]*\d+|s\d{1,2}|(disc|disk|cd|dvd)[ ._-]*\d+"
                      r"|specials|extras|featurettes|subs|subtitles|sample|samples|screens|screenshots|proof)$", re.I)
STOP = {"the", "a", "an", "and", "of"}


def words(text: str) -> set[str]:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z0-9]+", text)) - STOP


def named_after(folder: Path, root: Path, titles: list[str]) -> bool:
    """Is this the release folder of what was sorted, or a usual folder inside one?"""
    if INNER_RE.match(folder.name) and folder.parent != root:
        return True
    have = words(folder.name)
    return any(w and w <= have for w in map(words, titles))


def is_junk(f: Path, folder: Path) -> bool:
    name, ext = f.name.lower(), f.suffix.lower()
    rel_dirs = {p.lower() for p in f.relative_to(folder).parts[:-1]}
    if name in JUNK_NAMES or rel_dirs & {"@eadir", ".appledouble"}:
        return True
    if ext in VIDEO_EXTS:
        return is_sample(f)
    if ext in SUB_EXTS:
        return False  # a subtitle nobody took may still be wanted
    if ext in IMAGE_EXTS:
        try:
            return f.stat().st_size <= MAX_JUNK_IMAGE
        except OSError:
            return False
    return ext in JUNK_EXTS


def leftovers(folder: Path) -> list[Path] | None:
    """The files to remove for this folder to go, or None when something in it must stay."""
    files, total = [], 0
    for f in folder.rglob("*"):
        if f.is_symlink():
            return None
        if f.is_file():
            if not is_junk(f, folder):
                return None
            files.append(f)
            total += f.stat().st_size
    return files if total <= MAX_JUNK_TOTAL else None


def clean_source(folder: Path, unsorted_roots: list[Path], libraries: list[Path], backup_dir: Path,
                 ops: list[dict], titles: list[str]) -> list[str]:
    """Remove `folder` (and then emptied parents) when only junk is left. Appends undoable ops; returns what went."""
    removed = []
    folder = folder.resolve()
    while True:
        root = next((r for r in unsorted_roots if folder != r and folder.is_relative_to(r)), None)
        if root is None or any(folder == lib or folder.is_relative_to(lib) or lib.is_relative_to(folder)
                               for lib in libraries):
            break
        if not folder.is_dir() or not named_after(folder, root, titles):
            break
        try:
            files = leftovers(folder)
        except OSError:
            break
        if files is None:
            break
        for f in sorted(files):
            b = backup_dir / f"{len(ops)}-{f.name}"
            try:
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), b)
            except OSError:
                return removed  # leave the rest as it is; what moved is recorded for undo
            ops.append({"kind": "cleanup", "action": "replaced", "dst": str(f), "backup": str(b)})
        for d in sorted((p for p in folder.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                return removed
        try:
            folder.rmdir()
        except OSError:
            break
        removed.append(str(folder))
        folder = folder.parent
    return removed
