"""TheTVDB v4 (thetvdb.com): TV and movies. Needs an API key (and a subscriber PIN for user-supported keys)."""
from __future__ import annotations

import time
from functools import lru_cache

from .base import art_item, lang_list, EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta, year_of
from .http import HttpMixin

API = "https://api4.thetvdb.com/v4"
# Artwork type ids used by TheTVDB v4.
SERIES_POSTER, SERIES_BACKGROUND, SEASON_POSTER, MOVIE_POSTER, MOVIE_BACKGROUND = 2, 3, 7, 14, 15


def _year(v) -> int | None:
    try:
        return int(str(v)[:4]) if v else None
    except ValueError:
        return None


def _art(artworks, kind):
    best = sorted((a for a in artworks or [] if a.get("type") == kind), key=lambda a: -(a.get("score") or 0))
    return best[0]["image"] if best else None


def _remote(ids, *names):
    for r in ids or []:
        if any(n.lower() in (r.get("sourceName") or "").lower() for n in names):
            return str(r.get("id") or "")
    return ""


class TVDBProvider(HttpMixin, Provider):
    name = "tvdb"

    def __init__(self, api_key: str, pin: str = "", language: str = "en-US"):
        if not api_key:
            raise ProviderError("tvdb: no API key configured (add it in Settings)")
        self.api_key, self.pin = api_key, pin
        three = {"en": "eng", "es": "spa", "fr": "fra", "de": "deu", "it": "ita", "pt": "por", "nl": "nld", "ja": "jpn",
                 "ca": "cat", "ko": "kor", "zh": "zho", "ru": "rus", "pl": "pol", "sv": "swe", "da": "dan", "no": "nor",
                 "fi": "fin", "tr": "tur", "el": "ell", "he": "heb", "ar": "ara", "hu": "hun", "cs": "ces", "ro": "ron"}
        self.langs3 = list(dict.fromkeys(three.get(x[:2], "eng") for x in lang_list(language)))
        self.lang3 = self.langs3[0]
        self._http = None
        self._token, self._token_time = None, 0.0
        self.movie = lru_cache(maxsize=256)(self._movie)
        self.show = lru_cache(maxsize=256)(self._show)
        self.episode = lru_cache(maxsize=2048)(self._episode)

    def _auth(self) -> dict:
        if not self._token or time.time() - self._token_time > 20 * 86400:  # tokens last a month
            body = {"apikey": self.api_key}
            if self.pin:
                body["pin"] = self.pin
            try:
                r = self._client().post(f"{API}/login", json=body)
            except Exception as e:  # noqa: BLE001
                raise ProviderError(f"tvdb: cannot reach login: {e}") from e
            if r.status_code != 200:
                raise ProviderError("tvdb: API key rejected")
            self._token, self._token_time = r.json()["data"]["token"], time.time()
        return {"Authorization": f"Bearer {self._token}", "Accept-Language": self.lang3}

    def _get(self, path, allow_404=False, **params):
        params = {k: v for k, v in params.items() if v is not None}
        data = self._get_json(f"{API}{path}", params=params, headers=self._auth(), allow_404=allow_404)
        return (data or {}).get("data")

    def _name(self, d) -> str:
        tr = {t.get("language"): t.get("name") for t in (d.get("translations") or {}).get("nameTranslations") or []}
        for lang in self.langs3:
            if tr.get(lang):
                return tr[lang]
        return d.get("name", "")

    def _search(self, query, kind, year):
        rows = self._get("/search", query=query, type=kind, year=year) or []
        if year and not rows:
            rows = self._get("/search", query=query, type=kind) or []
        out = []
        for r in rows[:10]:
            name = (r.get("translations") or {}).get(self.lang3) or r.get("name", "")
            out.append(Match("tvdb", str(r.get("tvdb_id") or r.get("id", "")).split("-")[-1], "tv" if kind == "series" else "movie",
                             name, _year(r.get("year")), (r.get("overviews") or {}).get(self.lang3) or r.get("overview", ""),
                             r.get("image_url") or r.get("thumbnail")))
        return out

    def search_tv(self, query, year=None):
        return self._search(query, "series", year)

    def search_movie(self, query, year=None):
        return self._search(query, "movie", year)

    def _show(self, id):
        d = self._get(f"/series/{id}/extended", meta="translations", short="false")
        seasons = {}
        for s in d.get("seasons") or []:
            if (s.get("type") or {}).get("type") == "official" and s.get("image"):
                seasons[s["number"]] = s["image"]
        return ShowMeta(
            provider="tvdb", id=str(d["id"]), title=self._name(d), year=_year(d.get("year") or d.get("firstAired")),
            overview=d.get("overview") or "", genres=[g["name"] for g in d.get("genres") or []],
            network=((d.get("originalNetwork") or {}).get("name") or ""), status=((d.get("status") or {}).get("name") or ""),
            premiered=d.get("firstAired") or "", rating=d.get("score"),
            imdb_id=_remote(d.get("remoteIds"), "imdb"), tmdb_id=_remote(d.get("remoteIds"), "themoviedb"),
            tvdb_id=str(d["id"]), poster_url=d.get("image") or _art(d.get("artworks"), SERIES_POSTER),
            fanart_url=_art(d.get("artworks"), SERIES_BACKGROUND), season_posters=seasons,
        )

    def _episode(self, show_id, season, episode):
        d = self._get(f"/series/{show_id}/episodes/default", allow_404=True, season=season, episodeNumber=episode) or {}
        eps = d.get("episodes") or []
        if not eps:
            return EpisodeMeta(season=season, episode=episode)
        e = eps[0]
        return EpisodeMeta(season=season, episode=episode, title=e.get("name") or "", overview=e.get("overview") or "",
                           aired=e.get("aired") or "", still_url=e.get("image"))

    def episode_list(self, show_id):
        out, page = [], 0
        while page < 50:
            d = self._get(f"/series/{show_id}/episodes/default", allow_404=True, page=page) or {}
            eps = d.get("episodes") or []
            out += [EpisodeMeta(season=e.get("seasonNumber") or 0, episode=e.get("number") or 0, title=e.get("name") or "",
                                aired=e.get("aired") or "") for e in eps if e.get("number")]
            if len(eps) < 500:
                break
            page += 1
        return out

    def episode_by_date(self, show_id, date):
        d = self._get(f"/series/{show_id}/episodes/default", allow_404=True, airDate=date) or {}
        eps = d.get("episodes") or []
        if not eps:
            return None
        e = eps[0]
        return EpisodeMeta(season=e.get("seasonNumber") or 0, episode=e.get("number") or 0, title=e.get("name") or "",
                           overview=e.get("overview") or "", aired=e.get("aired") or date, still_url=e.get("image"))

    def art_options(self, kind, id):
        path = f"/movies/{id}/extended" if kind == "movie" else f"/series/{id}/extended"
        d = self._get(path, allow_404=True, short="false") or {}
        types = {MOVIE_POSTER: "poster", MOVIE_BACKGROUND: "fanart"} if kind == "movie" else \
            {SERIES_POSTER: "poster", SERIES_BACKGROUND: "fanart", 1: "banner"}
        out: dict[str, list[dict]] = {}
        for a in sorted(d.get("artworks") or [], key=lambda a: -(a.get("score") or 0)):
            t = types.get(a.get("type"))
            if t and a.get("image"):
                out.setdefault(t, []).append(art_item(a["image"], a.get("thumbnail"), a.get("language") or "", a.get("score")))
        return out

    def _movie(self, id):
        d = self._get(f"/movies/{id}/extended", meta="translations", short="false")
        return MovieMeta(
            provider="tvdb", id=str(d["id"]), title=self._name(d), year=_year(d.get("year")),
            genres=[g["name"] for g in d.get("genres") or []], runtime=d.get("runtime"), rating=d.get("score"),
            studios=[s.get("name", "") for s in d.get("studios") or []],
            imdb_id=_remote(d.get("remoteIds"), "imdb"), tmdb_id=_remote(d.get("remoteIds"), "themoviedb"),
            poster_url=d.get("image") or _art(d.get("artworks"), MOVIE_POSTER),
            fanart_url=_art(d.get("artworks"), MOVIE_BACKGROUND),
        )
