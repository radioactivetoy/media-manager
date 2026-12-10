"""Trakt (trakt.tv): movies and TV. Needs a free app Client ID. Trakt has no artwork; add Fanart.tv for images."""
from __future__ import annotations

from functools import lru_cache

from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta
from .http import HttpMixin

API = "https://api.trakt.tv"


class TraktProvider(HttpMixin, Provider):
    name = "trakt"

    def __init__(self, client_id: str):
        if not client_id:
            raise ProviderError("trakt: no Client ID configured (add it in Settings)")
        self.headers = {"trakt-api-version": "2", "trakt-api-key": client_id, "Content-Type": "application/json"}
        self._http = None
        self.movie = lru_cache(maxsize=256)(self._movie)
        self.show = lru_cache(maxsize=256)(self._show)
        self.episode = lru_cache(maxsize=2048)(self._episode)

    def _get(self, path, allow_404=False, **params):
        params = {k: v for k, v in params.items() if v is not None}
        return self._get_json(f"{API}{path}", params=params, headers=self.headers, allow_404=allow_404)

    def _search(self, query, kind, year):
        rows = self._get(f"/search/{kind}", query=query, years=year, extended="full") or []
        if year and not rows:
            rows = self._get(f"/search/{kind}", query=query, extended="full") or []
        out = []
        for r in rows[:10]:
            x = r.get(kind) or {}
            out.append(Match("trakt", str(x["ids"]["trakt"]), "tv" if kind == "show" else "movie", x.get("title", ""),
                             x.get("year"), x.get("overview") or ""))
        return out

    def search_movie(self, query, year=None):
        return self._search(query, "movie", year)

    def search_tv(self, query, year=None):
        return self._search(query, "show", year)

    def _movie(self, id):
        d = self._get(f"/movies/{id}", extended="full")
        ids = d.get("ids", {})
        return MovieMeta(provider="trakt", id=str(ids.get("trakt", id)), title=d.get("title", ""), year=d.get("year"),
                         overview=d.get("overview") or "", tagline=d.get("tagline") or "",
                         genres=[g.title() for g in d.get("genres") or []], runtime=d.get("runtime"),
                         rating=d.get("rating"), release_date=d.get("released") or "",
                         imdb_id=ids.get("imdb") or "", tmdb_id=str(ids.get("tmdb") or ""))

    def _show(self, id):
        d = self._get(f"/shows/{id}", extended="full")
        ids = d.get("ids", {})
        return ShowMeta(provider="trakt", id=str(ids.get("trakt", id)), title=d.get("title", ""), year=d.get("year"),
                        overview=d.get("overview") or "", genres=[g.title() for g in d.get("genres") or []],
                        network=d.get("network") or "", status=(d.get("status") or "").title(),
                        premiered=(d.get("first_aired") or "")[:10], rating=d.get("rating"),
                        imdb_id=ids.get("imdb") or "", tmdb_id=str(ids.get("tmdb") or ""), tvdb_id=str(ids.get("tvdb") or ""))

    def episode_list(self, show_id):
        seasons = self._get(f"/shows/{show_id}/seasons", allow_404=True, extended="full,episodes") or []
        return [EpisodeMeta(season=e.get("season") or 0, episode=e.get("number") or 0, title=e.get("title") or "",
                            aired=(e.get("first_aired") or "")[:10])
                for se in seasons for e in se.get("episodes") or [] if e.get("number")]

    def _episode(self, show_id, season, episode):
        d = self._get(f"/shows/{show_id}/seasons/{season}/episodes/{episode}", allow_404=True, extended="full")
        if not d:
            return EpisodeMeta(season=season, episode=episode)
        return EpisodeMeta(season=season, episode=episode, title=d.get("title") or "", overview=d.get("overview") or "",
                           aired=(d.get("first_aired") or "")[:10], rating=d.get("rating"))
