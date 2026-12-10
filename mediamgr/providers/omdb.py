"""OMDb (omdbapi.com): IMDb data for movies and TV. Free key, 1,000 requests a day."""
from __future__ import annotations

import re
from functools import lru_cache

from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta
from .http import HttpMixin

API = "https://www.omdbapi.com/"


def _na(v):
    return "" if v in (None, "N/A") else v


def _year(v) -> int | None:
    m = re.match(r"\d{4}", _na(v) or "")
    return int(m.group()) if m else None


def _num(v, cast=float):
    try:
        return cast(re.match(r"[\d.]+", _na(v)).group())
    except (AttributeError, ValueError, TypeError):
        return None


class OMDbProvider(HttpMixin, Provider):
    name = "omdb"

    def __init__(self, api_key: str):
        if not api_key:
            raise ProviderError("omdb: no API key configured (add it in Settings)")
        self.api_key = api_key
        self._http = None
        self.movie = lru_cache(maxsize=256)(self._movie)
        self.show = lru_cache(maxsize=256)(self._show)
        self.episode = lru_cache(maxsize=2048)(self._episode)

    def _get(self, **params):
        params = {k: v for k, v in params.items() if v is not None}
        params["apikey"] = self.api_key
        d = self._get_json(API, params=params)
        if d.get("Response") == "False":
            if "limit" in (d.get("Error") or "").lower() or "invalid api key" in (d.get("Error") or "").lower():
                raise ProviderError(f"omdb: {d['Error']}")
            return None
        return d

    def _search(self, query, kind, year):
        d = self._get(s=query, type=kind, y=year) or (self._get(s=query, type=kind) if year else None) or {}
        return [Match("omdb", r["imdbID"], "tv" if kind == "series" else "movie", r.get("Title", ""), _year(r.get("Year")),
                      "", _na(r.get("Poster")) or None) for r in d.get("Search", [])[:10]]

    def search_movie(self, query, year=None):
        return self._search(query, "movie", year)

    def search_tv(self, query, year=None):
        return self._search(query, "series", year)

    def _movie(self, id):
        d = self._get(i=id, plot="full")
        if not d:
            raise ProviderError(f"omdb: no title {id}")
        return MovieMeta(provider="omdb", id=id, title=d.get("Title", ""), year=_year(d.get("Year")),
                         overview=_na(d.get("Plot")), genres=[g.strip() for g in _na(d.get("Genre")).split(",") if g.strip()],
                         studios=[s.strip() for s in _na(d.get("Production")).split(",") if s.strip()],
                         runtime=_num(d.get("Runtime"), int), rating=_num(d.get("imdbRating")),
                         release_date=_na(d.get("Released")), imdb_id=id, poster_url=_na(d.get("Poster")) or None)

    def _show(self, id):
        d = self._get(i=id, plot="full")
        if not d:
            raise ProviderError(f"omdb: no title {id}")
        return ShowMeta(provider="omdb", id=id, title=d.get("Title", ""), year=_year(d.get("Year")),
                        overview=_na(d.get("Plot")), genres=[g.strip() for g in _na(d.get("Genre")).split(",") if g.strip()],
                        premiered=_na(d.get("Released")), rating=_num(d.get("imdbRating")), imdb_id=id,
                        poster_url=_na(d.get("Poster")) or None)

    def _episode(self, show_id, season, episode):
        d = self._get(i=show_id, Season=season, Episode=episode)
        if not d:
            return EpisodeMeta(season=season, episode=episode)
        return EpisodeMeta(season=season, episode=episode, title=_na(d.get("Title")), overview=_na(d.get("Plot")),
                           aired=_na(d.get("Released")), rating=_num(d.get("imdbRating")),
                           still_url=_na(d.get("Poster")) or None)
