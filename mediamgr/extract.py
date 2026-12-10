"""Extract compressed releases (RAR sets, ZIP, 7z) next to themselves, so the next scan finds the video.

Why a program and not a Python library: there is no maintained pure-Python decompressor for RAR (RAR 5 in
particular); the Python "rarfile" package is itself a wrapper that calls one of these programs. So the app calls
the best one it finds, in this order:

- unrar     RARLAB's own tool: every RAR version, multi-volume sets, fastest. In the Docker image.
- 7zz / 7z  7-Zip: RAR (when its RAR codec is installed), ZIP, 7z. On Windows it is found in Program Files.
- bsdtar    libarchive: ZIP, 7z, RAR 4 and most RAR 5. In the Docker image as a fallback.
- unar      The Unarchiver (macOS/Linux).
ZIP files also work with nothing installed (Python's own zipfile).

Archives are kept (a torrent may still be seeding them) and nothing is overwritten.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

TOOLS = ("unrar", "7zz", "7z", "bsdtar", "unar")
_WIN_7Z = [r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"]
FIRST_PART = re.compile(r"\.part0*1\.rar$", re.I)
LATER_PART = re.compile(r"\.part0*([2-9]|\d{2,})\.rar$", re.I)


class ExtractError(Exception):
    pass


def find_tool() -> tuple[str, str] | None:
    """(name, path) of the first extraction program found, or None."""
    for name in TOOLS:
        path = shutil.which(name)
        if path:
            return name, path
    if os.name == "nt":
        for path in _WIN_7Z:
            if Path(path).is_file():
                return "7z", path
    return None


def main_archive(folder: Path) -> Path | None:
    """The file to open: name.rar (old style, with .r00 .r01 ...), name.part01.rar, or a single .zip / .7z."""
    files = sorted(p for p in folder.iterdir() if p.is_file())
    for p in files:
        if FIRST_PART.search(p.name):
            return p
    for p in files:
        if p.suffix.lower() == ".rar" and not LATER_PART.search(p.name):
            return p
    for p in files:
        if p.suffix.lower() in (".zip", ".7z"):
            return p
    return None


def command(tool: tuple[str, str], archive: Path, dest: Path) -> list[str]:
    name, path = tool
    if name == "unrar":
        return [path, "x", "-o-", "-y", "-idq", str(archive), str(dest) + os.sep]  # -o- never overwrite
    if name in ("7z", "7zz"):
        return [path, "x", "-aos", "-y", "-bd", f"-o{dest}", str(archive)]  # -aos skip existing files
    if name == "bsdtar":
        return [path, "-x", "-k", "-f", str(archive), "-C", str(dest)]  # -k keep existing files
    if name == "unar":
        return [path, "-no-directory", "-no-recursion", "-s", "-o", str(dest), str(archive)]  # -s skip existing
    raise ExtractError(f"unknown tool {name}")


def extract(folder: str | Path, timeout: int = 6 * 3600) -> dict:
    """Extract the release in this folder into the same folder. Returns what was added."""
    folder = Path(folder)
    archive = main_archive(folder)
    if not archive:
        raise ExtractError(f"No RAR, ZIP or 7z file in {folder.name}.")
    before = {p for p in folder.rglob("*")}
    tool = find_tool()
    if archive.suffix.lower() == ".zip" and (tool is None or tool[0] == "unrar"):
        try:
            with zipfile.ZipFile(archive) as z:
                for m in z.infolist():
                    if not (folder / m.filename).exists():
                        z.extract(m, folder)  # zipfile drops "../" and absolute parts of names
        except (zipfile.BadZipFile, OSError) as e:
            raise ExtractError(f"{archive.name}: {e}") from None
        used = "Python zipfile"
    else:
        if not tool:
            raise ExtractError("No program to extract RAR or 7z files was found. The Docker image has one; on a PC "
                               "install 7-Zip (Windows) or unrar (Linux), then try again.")
        try:
            r = subprocess.run(command(tool, archive, folder), capture_output=True, text=True, timeout=timeout,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise ExtractError(f"{archive.name}: still not done after {timeout // 3600} h, stopped.") from None
        except OSError as e:
            raise ExtractError(f"{tool[0]} could not start: {e}") from None
        if r.returncode != 0:
            msg = (r.stderr or r.stdout or "").strip().splitlines()
            raise ExtractError(f"{tool[0]} could not extract {archive.name}: {msg[-1] if msg else f'exit code {r.returncode}'}")
        used = tool[0]
    added = sorted(str(p) for p in folder.rglob("*") if p not in before and p.is_file())
    if not added:
        raise ExtractError(f"{archive.name} gave no new files (already extracted?).")
    return {"archive": str(archive), "files": added, "tool": used}
