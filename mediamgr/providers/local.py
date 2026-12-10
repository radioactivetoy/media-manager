"""Local files: the .nfo files and artwork already sitting next to a video (written by this app, Kodi,
Jellyfin, tinyMediaManager...). Not searchable; a title gets this source when its folder already has data.

Ids: a movie is the path of its .nfo file; a show is the path of the folder holding tvshow.nfo.
Images are "local://<absolute path>"."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta, year_of

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".tbn")
ART_TYPES = ("poster", "fanart", "clearlogo", "clearart", "banner", "landscape")
SCHEME = "local://"


def _url(p: Path | None) -> str | None:
    return f"{SCHEME}{p}" if p else None


def _image(folder: Path, *names: str) -> Path | None:
    for n in names:
        for ext in IMAGE_EXTS:
            p = folder / f"{n}{ext}"
            if p.is_file():
                return p
    return None


def parse_nfo(path: Path) -> ET.Element | None:
    """The XML root of a Kodi-style .nfo, or None for scene release notes and other non-XML .nfo files."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    start = data.find(b"<")
    if start < 0:
        return None
    # Kodi allows a trailing URL line after the XML; keep only the first document.
    m = re.search(rb"</(movie|tvshow|episodedetails)>", data)
    chunk = data[start:m.end()] if m else data[start:]
    if b"<episodedetails" in chunk and chunk.count(b"<episodedetails") > 1:
        chunk = chunk[:chunk.find(b"</episodedetails>") + len(b"</episodedetails>")]
    try:
        root = ET.fromstring(chunk.split(b"?>", 1)[1] if chunk.startswith(b"<?xml") else chunk)
    except ET.ParseError:
        return None
    return root if root.tag in ("movie", "tvshow", "episodedetails") else None


def _t(root, tag) -> str:
    el = root.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def _ids(root) -> dict[str, str]:
    ids = {}
    for u in root.findall("uniqueid"):
        if u.text and u.get("type"):
            ids[u.get("type").lower()] = u.text.strip()
    legacy = {"imdb": ["imdb_id", "imdbid"], "tmdb": ["tmdbid", "tmdb_id"], "tvdb": ["tvdbid", "tvdb_id"]}
    for k, tags in legacy.items():
        for tag in tags:
            if not ids.get(k) and _t(root, tag):
                ids[k] = _t(root, tag)
    if not ids.get("imdb") and _t(root, "id").startswith("tt"):
        ids["imdb"] = _t(root, "id")
    return ids


def _set_name(root) -> str:
    s = root.find("set")
    if s is None:
        return ""
    return (s.findtext("name") or s.text or "").strip()


def _rating(root) -> float | None:
    for path in ("rating", "ratings/rating/value"):
        try:
            v = _t(root, path)
            if v:
                return float(v)
        except ValueError:
            pass
    return None


def _year(root) -> int | None:
    y = _t(root, "year")
    if y.isdigit():
        return int(y)
    return year_of(_t(root, "premiered") or _t(root, "aired"))


def movie_nfo_for(video: Path) -> Path | None:
    for p in (video.with_suffix(".nfo"), video.parent / "movie.nfo"):
        if p.is_file():
            r = parse_nfo(p)
            if r is not None and r.tag == "movie":
                return p
    # The video was renamed by hand: a folder with one video and one movie .nfo still belongs together.
    lone = lone_nfo(video.parent)
    if lone and parse_nfo(lone) is not None and parse_nfo(lone).tag == "movie":
        return lone
    return None


def lone_nfo(folder: Path) -> Path | None:
    from ..scanner import VIDEO_EXTS
    try:
        files = [f for f in folder.iterdir() if f.is_file()]
    except OSError:
        return None
    videos = [f for f in files if f.suffix.lower() in VIDEO_EXTS and "sample" not in f.stem.lower()]
    nfos = [f for f in files if f.suffix.lower() == ".nfo" and f.name.lower() not in ("tvshow.nfo", "season.nfo")]
    return nfos[0] if len(videos) == 1 and len(nfos) == 1 else None


def show_root_for(video: Path, stop: list[Path]) -> Path | None:
    """The folder with tvshow.nfo: the video's folder, its parent (Season XX/) or grandparent."""
    folder = video.parent
    for _ in range(3):
        nfo = folder / "tvshow.nfo"
        if nfo.is_file():
            r = parse_nfo(nfo)
            if r is not None and r.tag == "tvshow":
                return folder
        if folder.resolve() in stop or folder.parent == folder:
            break
        folder = folder.parent
    return None


def find_local(video: Path, kind_hint: str, stop: list[Path]) -> Match | None:
    """A Match for the data already next to this video, or None."""
    order = ("tv", "movie") if kind_hint == "episode" else ("movie", "tv")
    for kind in order:
        if kind == "movie":
            nfo = movie_nfo_for(video)
            if nfo:
                r = parse_nfo(nfo)
                return Match("local", str(nfo), "movie", _t(r, "title") or video.stem, _year(r), _t(r, "plot"),
                             _url(_image(nfo.parent, f"{video.stem}-poster", "poster", "folder", "cover")))
        else:
            root = show_root_for(video, stop)
            if root:
                r = parse_nfo(root / "tvshow.nfo")
                return Match("local", str(root), "tv", _t(r, "title") or root.name, _year(r), _t(r, "plot"),
                             _url(_image(root, "poster", "folder")))
    return None


class LocalProvider(Provider):
    name = "local"

    def __init__(self):
        self.movie = lru_cache(maxsize=512)(self._movie)
        self.show = lru_cache(maxsize=256)(self._show)

    def search_movie(self, query, year=None):
        raise ProviderError("Local files can't be searched. They are used when a folder already has .nfo files.")

    search_tv = search_movie

    def _movie(self, id):
        nfo = Path(id)
        r = parse_nfo(nfo)
        if r is None or r.tag != "movie":
            raise ProviderError(f"local: no movie .nfo at {nfo}")
        ids, folder, stem = _ids(r), nfo.parent, nfo.stem
        extra = {t: _url(p) for t in ART_TYPES[2:] if (p := _image(folder, f"{stem}-{t}", t))}
        return MovieMeta(
            provider="local", id=str(nfo), title=_t(r, "title") or stem, year=_year(r),
            original_title=_t(r, "originaltitle"), overview=_t(r, "plot"), tagline=_t(r, "tagline"),
            genres=[g.text.strip() for g in r.findall("genre") if g.text], studios=[s.text.strip() for s in r.findall("studio") if s.text],
            runtime=int(_t(r, "runtime")) if _t(r, "runtime").isdigit() else None, rating=_rating(r),
            release_date=_t(r, "premiered") or _t(r, "releasedate"), imdb_id=ids.get("imdb", ""), tmdb_id=ids.get("tmdb", ""),
            poster_url=_url(_image(folder, f"{stem}-poster", "poster", "folder", "cover")),
            fanart_url=_url(_image(folder, f"{stem}-fanart", "fanart", "backdrop")), extra_art=extra,
            collection=_set_name(r),
        )

    def _show(self, id):
        root = Path(id)
        r = parse_nfo(root / "tvshow.nfo")
        if r is None:
            raise ProviderError(f"local: no tvshow.nfo in {root}")
        ids = _ids(r)
        seasons = {}
        for p in root.iterdir():
            m = re.match(r"season(\d+|-specials)-poster$", p.stem, re.I)
            if m and p.suffix.lower() in IMAGE_EXTS:
                seasons[0 if m.group(1).lower() == "-specials" else int(m.group(1))] = _url(p)
        return ShowMeta(
            provider="local", id=str(root), title=_t(r, "title") or root.name, year=_year(r), overview=_t(r, "plot"),
            genres=[g.text.strip() for g in r.findall("genre") if g.text], network=_t(r, "studio"), status=_t(r, "status"),
            premiered=_t(r, "premiered"), rating=_rating(r), imdb_id=ids.get("imdb", ""), tmdb_id=ids.get("tmdb", ""),
            tvdb_id=ids.get("tvdb", ""), tvmaze_id=ids.get("tvmaze", ""),
            poster_url=_url(_image(root, "poster", "folder")), fanart_url=_url(_image(root, "fanart", "backdrop")),
            season_posters=seasons, extra_art={t: _url(p) for t in ART_TYPES[2:] if (p := _image(root, t))},
        )

    def _episodes(self, show_id) -> dict[tuple[int, int], tuple[Path, ET.Element]]:
        out = {}
        for nfo in Path(show_id).rglob("*.nfo"):
            r = parse_nfo(nfo)
            if r is not None and r.tag == "episodedetails" and _t(r, "season").isdigit() and _t(r, "episode").isdigit():
                out[(int(_t(r, "season")), int(_t(r, "episode")))] = (nfo, r)
        return out

    def episode(self, show_id, season, episode):
        hit = self._episodes(show_id).get((season, episode))
        if not hit:
            return EpisodeMeta(season=season, episode=episode)
        nfo, r = hit
        thumb = _image(nfo.parent, f"{nfo.stem}-thumb")
        return EpisodeMeta(season=season, episode=episode, title=_t(r, "title"), overview=_t(r, "plot"),
                           aired=_t(r, "aired"), rating=_rating(r), still_url=_url(thumb))

    def image(self, url):
        if not url.startswith(SCHEME):
            raise ProviderError("local: not a local image")
        p = Path(url[len(SCHEME):])
        if p.suffix.lower() not in IMAGE_EXTS:
            raise ProviderError("local: not an image file")
        try:
            return p.read_bytes()
        except OSError as e:
            raise ProviderError(f"local: cannot read {p.name}: {e.strerror}") from e
