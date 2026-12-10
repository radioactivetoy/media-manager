"""Kodi-style .nfo files (also read by Jellyfin, Emby and tinyMediaManager)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from .providers.base import EpisodeMeta, MovieMeta, ShowMeta


def _add(parent, tag, value):
    if value not in (None, "", []):
        ET.SubElement(parent, tag).text = str(value)


def _ids(root, provider: str, ids: dict[str, str], default: str):
    for kind, value in ids.items():
        if value:
            el = ET.SubElement(root, "uniqueid", type=kind)
            el.text = str(value)
            if kind == default:
                el.set("default", "true")


def _dump(root) -> bytes:
    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + ET.tostring(root, encoding="utf-8")


def movie_nfo(m: MovieMeta) -> bytes:
    r = ET.Element("movie")
    _add(r, "title", m.title)
    _add(r, "originaltitle", m.original_title)
    _add(r, "year", m.year)
    _add(r, "premiered", m.release_date)
    _add(r, "plot", m.overview)
    _add(r, "tagline", m.tagline)
    _add(r, "runtime", m.runtime)
    _add(r, "rating", m.rating)
    for g in m.genres:
        _add(r, "genre", g)
    for s in m.studios:
        _add(r, "studio", s)
    if m.collection:
        _add(ET.SubElement(r, "set"), "name", m.collection)
    _ids(r, m.provider, {"tmdb": m.tmdb_id, "imdb": m.imdb_id, m.provider: m.id if m.provider not in ("tmdb",) else ""},
         "tmdb" if m.tmdb_id else m.provider)
    return _dump(r)


def show_nfo(s: ShowMeta) -> bytes:
    r = ET.Element("tvshow")
    _add(r, "title", s.title)
    _add(r, "year", s.year)
    _add(r, "premiered", s.premiered)
    _add(r, "plot", s.overview)
    _add(r, "status", s.status)
    _add(r, "studio", s.network)
    _add(r, "rating", s.rating)
    for g in s.genres:
        _add(r, "genre", g)
    ids = {"tmdb": s.tmdb_id, "tvdb": s.tvdb_id, "imdb": s.imdb_id, "tvmaze": s.tvmaze_id}
    if s.provider not in ids:
        ids[s.provider] = s.id
    _ids(r, s.provider, ids, s.provider)
    return _dump(r)


def episode_nfo(show: ShowMeta, eps: list[EpisodeMeta]) -> bytes:
    """Multi-episode files get one <episodedetails> block per episode, which Kodi and Jellyfin both understand."""
    blocks = []
    for e in eps:
        r = ET.Element("episodedetails")
        _add(r, "title", e.title)
        _add(r, "showtitle", show.title)
        _add(r, "season", e.season)
        _add(r, "episode", e.episode)
        _add(r, "aired", e.aired)
        _add(r, "plot", e.overview)
        _add(r, "rating", e.rating)
        ET.indent(r)
        blocks.append(ET.tostring(r, encoding="utf-8"))
    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + b"\n".join(blocks) + b"\n"
