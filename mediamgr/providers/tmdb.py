"""The Movie Database (themoviedb.org): movies and TV. Needs a free API key (v3 key or v4 read token)."""
from __future__ import annotations

from functools import lru_cache

from .base import art_item, EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta, year_of
from .http import HttpMixin

API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/"


def _img(path: str | None, size: str = "original") -> str | None:
    return f"{IMG}{size}{path}" if path else None


class TMDBProvider(HttpMixin, Provider):
    name = "tmdb"

    def __init__(self, api_key: str, language: str = "en-US"):
        if not api_key:
            raise ProviderError("tmdb: no API key configured (set TMDB_API_KEY or add it in Settings)")
        self.api_key = api_key
        self.language = language
        self._http = None
        self.movie = lru_cache(maxsize=256)(self._movie)
        self.show = lru_cache(maxsize=256)(self._show)
        self.episode = lru_cache(maxsize=2048)(self._episode)

    def _get(self, path: str, allow_404=False, **params):
        if "language" not in params:
            params["language"] = self.language
        params = {k: v for k, v in params.items() if v is not None}
        headers = {}
        if self.api_key.startswith("eyJ"):  # v4 read access token
            headers["Authorization"] = f"Bearer {self.api_key}"
        else:
            params["api_key"] = self.api_key
        return self._get_json(f"{API}{path}", params=params, headers=headers, allow_404=allow_404)

    def search_movie(self, query, year=None):
        data = self._get("/search/movie", query=query, year=year)
        if year and not data.get("results"):
            data = self._get("/search/movie", query=query)
        return [
            Match("tmdb", str(r["id"]), "movie", r.get("title", ""), year_of(r.get("release_date")),
                  r.get("overview", ""), _img(r.get("poster_path"), "w185"))
            for r in data.get("results", [])[:10]
        ]

    def search_tv(self, query, year=None):
        data = self._get("/search/tv", query=query, first_air_date_year=year)
        if year and not data.get("results"):
            data = self._get("/search/tv", query=query)
        return [
            Match("tmdb", str(r["id"]), "tv", r.get("name", ""), year_of(r.get("first_air_date")),
                  r.get("overview", ""), _img(r.get("poster_path"), "w185"))
            for r in data.get("results", [])[:10]
        ]

    def _movie(self, id):
        d = self._get(f"/movie/{id}")
        return MovieMeta(
            provider="tmdb", id=str(d["id"]), title=d.get("title", ""), year=year_of(d.get("release_date")),
            original_title=d.get("original_title", ""), overview=d.get("overview", ""), tagline=d.get("tagline", ""),
            genres=[g["name"] for g in d.get("genres", [])],
            studios=[c["name"] for c in d.get("production_companies", [])],
            runtime=d.get("runtime"), rating=d.get("vote_average"), release_date=d.get("release_date", ""),
            imdb_id=d.get("imdb_id") or "", tmdb_id=str(d["id"]),
            poster_url=_img(d.get("poster_path")), fanart_url=_img(d.get("backdrop_path")),
        )

    def _show(self, id):
        d = self._get(f"/tv/{id}", append_to_response="external_ids")
        ext = d.get("external_ids") or {}
        return ShowMeta(
            provider="tmdb", id=str(d["id"]), title=d.get("name", ""), year=year_of(d.get("first_air_date")),
            overview=d.get("overview", ""), genres=[g["name"] for g in d.get("genres", [])],
            network=", ".join(n["name"] for n in d.get("networks", [])), status=d.get("status", ""),
            premiered=d.get("first_air_date", ""), rating=d.get("vote_average"),
            imdb_id=ext.get("imdb_id") or "", tmdb_id=str(d["id"]), tvdb_id=str(ext.get("tvdb_id") or ""),
            poster_url=_img(d.get("poster_path")), fanart_url=_img(d.get("backdrop_path")),
            season_posters={s["season_number"]: _img(s["poster_path"]) for s in d.get("seasons", []) if s.get("poster_path")},
        )

    def art_options(self, kind, id):
        lang = self.language[:2]
        d = self._get(f"/{'movie' if kind == 'movie' else 'tv'}/{id}/images", allow_404=True,
                      language=None, include_image_language=f"{lang},en,null") or {}
        def items(key, thumb, textless_first=False):
            def rank(i):  # posters and logos: your language, then textless; backgrounds: textless first
                code = i.get("iso_639_1")
                order = (None, lang) if textless_first else (lang, None)
                return (order.index(code) if code in order else 2, -(i.get("vote_average") or 0))
            rows = sorted(d.get(key) or [], key=rank)
            return [art_item(_img(i["file_path"]), _img(i["file_path"], thumb), i.get("iso_639_1") or "",
                             i.get("vote_count") or 0) for i in rows[:30] if i.get("file_path")]
        return {k: v for k, v in {"poster": items("posters", "w342"), "fanart": items("backdrops", "w300", True),
                                  "clearlogo": items("logos", "w300")}.items() if v}

    def _episode(self, show_id, season, episode):
        d = self._get(f"/tv/{show_id}/season/{season}/episode/{episode}", allow_404=True)
        if not d:
            return EpisodeMeta(season=season, episode=episode)
        return EpisodeMeta(
            season=season, episode=episode, title=d.get("name", ""), overview=d.get("overview", ""),
            aired=d.get("air_date") or "", rating=d.get("vote_average"), still_url=_img(d.get("still_path")),
        )
