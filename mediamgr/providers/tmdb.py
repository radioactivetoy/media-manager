"""The Movie Database (themoviedb.org): movies and TV. Needs a free API key (v3 key or v4 read token)."""
from __future__ import annotations

from functools import lru_cache

from .base import art_item, lang_list, EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta, year_of
from .http import HttpMixin

import re

API = "https://api.themoviedb.org/3"
# What TMDB returns when an episode has no title in that language: "Episode 3", "Episodio 3", "Épisode 3"...
GENERIC_EP = re.compile(r"^(episode|episodio|épisode|episódio|folge|aflevering|odcinek|avsnitt|afsnit|jakso|bölüm|эпизод|серия)\s*\d+$", re.I)
IMG = "https://image.tmdb.org/t/p/"


def _img(path: str | None, size: str = "original") -> str | None:
    return f"{IMG}{size}{path}" if path else None


class TMDBProvider(HttpMixin, Provider):
    name = "tmdb"

    def __init__(self, api_key: str, language: str = "en-US"):
        if not api_key:
            raise ProviderError("tmdb: no API key configured (set TMDB_API_KEY or add it in Settings)")
        self.api_key = api_key
        self.languages = lang_list(language)  # in order of preference; later ones fill gaps
        self.language = self.languages[0]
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

    def _fill(self, path, d, keys, **params):
        """Missing text in your first language (TMDB leaves it empty) is taken from the next languages."""
        for lang in self.languages[1:]:
            missing = [k for k in keys if not d.get(k) or GENERIC_EP.match(str(d.get(k)))]
            if not missing:
                break
            alt = self._get(path, allow_404=True, language=lang, **params) or {}
            for k in missing:
                if alt.get(k) and not GENERIC_EP.match(str(alt[k])):
                    d[k] = alt[k]
        return d

    def _movie(self, id):
        d = self._fill(f"/movie/{id}", self._get(f"/movie/{id}"), ("overview", "tagline"))
        return MovieMeta(
            provider="tmdb", id=str(d["id"]), title=d.get("title", ""), year=year_of(d.get("release_date")),
            original_title=d.get("original_title", ""), overview=d.get("overview", ""), tagline=d.get("tagline", ""),
            genres=[g["name"] for g in d.get("genres", [])],
            studios=[c["name"] for c in d.get("production_companies", [])],
            runtime=d.get("runtime"), rating=d.get("vote_average"), release_date=d.get("release_date", ""),
            imdb_id=d.get("imdb_id") or "", tmdb_id=str(d["id"]),
            poster_url=_img(d.get("poster_path")), fanart_url=_img(d.get("backdrop_path")),
            collection=(d.get("belongs_to_collection") or {}).get("name") or "",
            collection_poster=_img((d.get("belongs_to_collection") or {}).get("poster_path")),
            collection_fanart=_img((d.get("belongs_to_collection") or {}).get("backdrop_path")),
        )

    def collection_parts(self, movie_id):
        d = self._get(f"/movie/{movie_id}")
        c = d.get("belongs_to_collection")
        if not c:
            return "", []
        cd = self._get(f"/collection/{c['id']}", allow_404=True) or {}
        return c.get("name", ""), [{"id": str(p["id"]), "title": p.get("title", ""), "year": year_of(p.get("release_date")),
                                    "released": p.get("release_date") or ""} for p in cd.get("parts") or []]

    def episode_list(self, show_id):
        d = self._get(f"/tv/{show_id}")
        out = []
        for s in d.get("seasons") or []:
            n = s.get("season_number")
            if n is None:
                continue
            sd = self._get(f"/tv/{show_id}/season/{n}", allow_404=True) or {}
            for e in sd.get("episodes") or []:
                out.append(EpisodeMeta(season=n, episode=e["episode_number"], title=e.get("name", ""),
                                       aired=e.get("air_date") or ""))
        return out

    def _show(self, id):
        d = self._fill(f"/tv/{id}", self._get(f"/tv/{id}", append_to_response="external_ids"), ("overview",))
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
        langs = list(dict.fromkeys(x[:2] for x in self.languages))
        d = self._get(f"/{'movie' if kind == 'movie' else 'tv'}/{id}/images", allow_404=True,
                      language=None, include_image_language=",".join([*langs, "en", "null"])) or {}
        def items(key, thumb, textless_first=False):
            def rank(i):  # posters and logos: your languages in order, then textless; backgrounds: textless first
                code = i.get("iso_639_1")
                order = (None, *langs) if textless_first else (*langs, None)
                return (order.index(code) if code in order else 2, -(i.get("vote_average") or 0))
            rows = sorted(d.get(key) or [], key=rank)
            return [art_item(_img(i["file_path"]), _img(i["file_path"], thumb), i.get("iso_639_1") or "",
                             i.get("vote_count") or 0) for i in rows[:30] if i.get("file_path")]
        return {k: v for k, v in {"poster": items("posters", "w342"), "fanart": items("backdrops", "w300", True),
                                  "clearlogo": items("logos", "w300")}.items() if v}

    def _episode(self, show_id, season, episode):
        path = f"/tv/{show_id}/season/{season}/episode/{episode}"
        d = self._get(path, allow_404=True)
        if not d:
            return EpisodeMeta(season=season, episode=episode)
        d = self._fill(path, d, ("name", "overview"))
        return EpisodeMeta(
            season=season, episode=episode, title=d.get("name", ""), overview=d.get("overview", ""),
            aired=d.get("air_date") or "", rating=d.get("vote_average"), still_url=_img(d.get("still_path")),
        )
