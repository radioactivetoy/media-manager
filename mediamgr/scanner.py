"""Find video files in a folder tree and guess what they are from their names."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from guessit import guessit

VIDEO_EXTS = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".mpg", ".mpeg", ".webm", ".flv"}
SUB_EXTS = {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup"}
ARCHIVE_RE = re.compile(r"\.(rar|r\d\d|zip|7z|part\d+\.rar)$", re.I)
SAMPLE_RE = re.compile(r"(^|[\W_])sample([\W_]|$)", re.I)
TRAILER_RE = re.compile(r"[\W_]trailer$", re.I)
SAMPLE_DIRS = {"sample", "samples"}
# Folders of bonus videos, mapped to the subfolder name Jellyfin/Plex/Kodi expect inside the movie folder.
EXTRA_DIRS = {"extras": "extras", "featurettes": "featurettes", "behind the scenes": "behind the scenes",
              "deleted scenes": "deleted scenes", "interviews": "interviews", "scenes": "scenes", "shorts": "shorts",
              "trailers": "trailers", "other": "other"}
SKIP_DIRS = {"@eadir", "#recycle", "#snapshot", ".ds_store", "incomplete", ".incomplete", "_incomplete", "tmp",
             "@recycle", "$recycle.bin", ".trash"}


@dataclass
class Guess:
    kind: str  # movie | episode
    title: str
    year: int | None = None
    season: int | None = None
    episodes: list[int] = field(default_factory=list)
    episode_title: str | None = None
    air_date: str | None = None  # daily shows named by date
    part: int | None = None  # CD1/CD2 style split movies
    edition: str | None = None
    absolute: bool = False  # anime-style "Show - 12" with no season

@dataclass
class MediaItem:
    path: str
    name: str
    size: int
    guess: Guess
    subtitles: list[str] = field(default_factory=list)
    extras: list[dict] = field(default_factory=list)  # {"path", "type"} bonus videos that belong with this movie
    # The release folder, when the video sits in its own torrent-style folder (used for title hints).
    folder: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS


def is_sample(path: Path) -> bool:
    return bool(SAMPLE_RE.search(path.stem)) or path.parent.name.lower() in SAMPLE_DIRS


def extra_type(path: Path) -> str | None:
    if TRAILER_RE.search(path.stem):
        return "trailers"
    return EXTRA_DIRS.get(path.parent.name.lower())


def guess_from_path(path: Path, root: Path | None = None) -> Guess:
    """Guess from the filename, borrowing from the release folder when the filename alone is poor."""
    g = dict(guessit(path.name))
    parent = path.parent
    if parent.name.lower().startswith("season") and parent.parent != root:
        parent = parent.parent  # "Show.Complete/Season 1/x.mkv": the show folder carries the hints
    if root is not None and parent != root and parent.is_relative_to(root):
        pg = dict(guessit(parent.name))
        t = str(g.get("title") or "")
        weak_title = not t or len(t) < 3 or (not g.get("year") and bool(re.search(r"\d{3,}$|^\w+-\w+$", t)))
        release_like = bool(pg.get("year") or pg.get("season") or pg.get("episode") or pg.get("release_group"))
        if g.get("type") == "movie" and pg.get("type") == "movie" and pg.get("year") and (not g.get("year") or weak_title):
            # "sparks-madmax720.mkv" / "fico-godfather-cd1.avi" inside "Movie.Name.YEAR.../": trust the folder
            g["title"], g["year"] = pg["title"], pg["year"]
            g.setdefault("edition", pg.get("edition"))
        elif weak_title and release_like and pg.get("title"):
            g["title"] = pg["title"]
        if g.get("type") == "episode" and "season" not in g and "season" in pg:
            g["season"] = pg["season"]
    kind = "episode" if g.get("type") == "episode" or "episode" in g or "date" in g else "movie"
    eps = g.get("episode")
    episodes = [eps] if isinstance(eps, int) else list(eps or [])
    title = str(g.get("title") or path.stem)
    season = g.get("season")
    if isinstance(season, list):
        season = season[0]
    absolute = kind == "episode" and season is None and bool(episodes)
    if absolute:
        season = 1
    year = g.get("year")
    if isinstance(year, list):
        year = year[0]
    part = g.get("cd") if isinstance(g.get("cd"), int) else None
    if kind == "movie" and g.get("part") and "part" not in title.lower():
        title = f"{title} Part {g['part']}"  # "Dune.Part.Two.2024" is part of the title, not a split file
    edition = g.get("edition")
    if isinstance(edition, list):
        edition = " ".join(edition)
    return Guess(
        kind=kind, title=title, year=year, season=season, episodes=episodes,
        episode_title=g.get("episode_title"), air_date=str(g["date"]) if g.get("date") else None,
        part=part, edition=edition, absolute=absolute,
    )


def find_subtitles(video: Path) -> list[Path]:
    """Subtitles next to the video that share its stem, or in a Subs/ folder of a single-video release."""
    stem = video.stem.lower()
    found = []
    for p in video.parent.iterdir():
        if p.is_file() and p.suffix.lower() in SUB_EXTS and p.stem.lower().startswith(stem):
            found.append(p)
    for subdir in ("subs", "Subs", "subtitles", "Subtitles"):
        d = video.parent / subdir
        if d.is_dir():
            videos_here = [p for p in video.parent.iterdir() if p.is_file() and is_video(p) and not is_sample(p)]
            for p in sorted(d.rglob("*")):
                if p.is_file() and p.suffix.lower() in SUB_EXTS:
                    # In a season pack, only take subs that name this episode.
                    if len(videos_here) == 1 or p.stem.lower().startswith(stem) or p.parent.name.lower() == stem:
                        found.append(p)
    return sorted(set(found))


def _skipped(rel_parts) -> bool:
    return any(p.lower() in SKIP_DIRS for p in rel_parts)


def scan(root: str | Path, min_mb: int = 0, recursive: bool = True, ignore=None) -> dict:
    """Returns {"items": [...], "archives": [...]}: sortable videos, plus RAR/ZIP sets that need extracting first.
    recursive=False looks only at the files directly in the folder (plus their Sample/Featurettes helpers)."""
    root = Path(root)
    base = root.parent if root.is_file() else root
    if root.is_file():
        paths = [root]
    elif recursive:
        paths = sorted(root.rglob("*"))
    else:
        paths = sorted(p for p in root.iterdir())
        for d in [p for p in paths if p.is_dir() and (p.name.lower() in EXTRA_DIRS or p.name.lower() in SAMPLE_DIRS)]:
            paths += sorted(d.iterdir())
    mains: list[tuple[Path, int]] = []
    extras: list[tuple[Path, str]] = []
    archive_dirs: dict[Path, list[str]] = {}
    for p in paths:
        if not p.is_file() or _skipped(p.relative_to(base).parts[:-1]) or (ignore and ignore(p)):
            continue
        if ARCHIVE_RE.search(p.name):
            archive_dirs.setdefault(p.parent, []).append(p.name)
            continue
        if not is_video(p) or is_sample(p):
            continue
        et = extra_type(p)
        if et:
            extras.append((p, et))
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue  # renamed or removed while we looked (a torrent client finishing a file)
        if min_mb and size < min_mb * 1024 * 1024:
            continue
        mains.append((p, size))

    items: list[MediaItem] = []
    for p, size in mains:
        items.append(MediaItem(
            path=str(p), name=p.name, size=size, guess=guess_from_path(p, base),
            subtitles=[str(s) for s in find_subtitles(p)],
            folder=str(p.parent) if p.parent != base else None,
        ))
    # Attach bonus videos to the single movie in the same release folder.
    for p, et in extras:
        release = p.parent.parent if p.parent.name.lower() in EXTRA_DIRS else p.parent
        owners = [i for i in items if Path(i.path).parent == release and i.guess.kind == "movie"]
        if owners:
            owners[0].extras.append({"path": str(p), "type": et})
    archives = []
    for d, names in archive_dirs.items():
        has_video = any(Path(i.path).parent == d for i in items)
        if not has_video:
            archives.append({"folder": str(d), "files": sorted(names),
                             "note": "Compressed release: extract it first, then scan again."})
    return {"items": items, "archives": archives}


def browse(path: str | Path, ignore=None) -> dict:
    """List one directory level for the folder browser: subfolders plus how many videos each contains."""
    path = Path(path)
    dirs, videos = [], []
    for p in sorted(path.iterdir(), key=lambda x: x.name.lower()):
        if p.name.startswith(".") or p.name.lower() in SKIP_DIRS or p.name.lower() in SAMPLE_DIRS:
            continue
        if ignore and ignore(p):
            continue
        if p.is_dir():
            try:
                count = sum(1 for f in p.rglob("*") if f.is_file() and is_video(f) and not is_sample(f)
                            and not (ignore and ignore(f)))
            except OSError:
                count = 0
            try:
                has_dirs = any(c.is_dir() and not c.name.startswith(".") and c.name.lower() not in SKIP_DIRS | SAMPLE_DIRS
                               for c in p.iterdir())
            except OSError:
                has_dirs = False
            dirs.append({"name": p.name, "path": str(p), "videos": count, "has_dirs": has_dirs})
        elif p.is_file() and is_video(p) and not is_sample(p):
            try:
                videos.append({"name": p.name, "path": str(p), "size": p.stat().st_size})
            except OSError:
                pass
    return {"path": str(path), "name": path.name, "parent": str(path.parent) if path.parent != path else None,
            "dirs": dirs, "videos": videos}
