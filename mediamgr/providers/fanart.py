"""Fanart.tv: extra artwork (posters, backgrounds, logos, clear art) keyed by TMDB/IMDb id (movies) or TVDB id (TV).
Not a search site: it fills in or improves the images of whatever site matched the title."""
from __future__ import annotations

from functools import lru_cache

from .http import HttpMixin

API = "https://webservice.fanart.tv/v3"


def _best(items, lang="en"):
    items = [i for i in items or [] if i.get("url")]
    items.sort(key=lambda i: (i.get("lang") not in (lang, "00", ""), -int(i.get("likes") or 0)))
    return items[0]["url"] if items else None


class FanartTV(HttpMixin):
    name = "fanart"

    def __init__(self, api_key: str, language: str = "en-US"):
        self.api_key, self.lang = api_key, language[:2]
        self._http = None
        self._get = lru_cache(maxsize=512)(self._fetch)

    def _fetch(self, path):
        try:
            return self._get_json(f"{API}{path}", params={"api_key": self.api_key}, allow_404=True) or {}
        except Exception as e:
            if "401" in str(e) or "rejected" in str(e):
                raise type(e)("Fanart.tv rejected the API key. Check it in Settings.") from e
            raise

    def movie_art(self, tmdb_id: str = "", imdb_id: str = "") -> dict:
        key = tmdb_id or imdb_id
        if not key:
            return {}
        d = self._get(f"/movies/{key}")
        return {k: v for k, v in {
            "poster": _best(d.get("movieposter"), self.lang), "fanart": _best(d.get("moviebackground"), self.lang),
            "clearlogo": _best(d.get("hdmovielogo") or d.get("movielogo"), self.lang),
            "clearart": _best(d.get("hdmovieclearart") or d.get("movieart"), self.lang),
            "banner": _best(d.get("moviebanner"), self.lang), "landscape": _best(d.get("moviethumb"), self.lang),
        }.items() if v}

    def show_art(self, tvdb_id: str) -> dict:
        if not tvdb_id:
            return {}
        d = self._get(f"/tv/{tvdb_id}")
        art = {k: v for k, v in {
            "poster": _best(d.get("tvposter"), self.lang), "fanart": _best(d.get("showbackground"), self.lang),
            "clearlogo": _best(d.get("hdtvlogo") or d.get("clearlogo"), self.lang),
            "clearart": _best(d.get("hdclearart") or d.get("clearart"), self.lang),
            "banner": _best(d.get("tvbanner"), self.lang), "landscape": _best(d.get("tvthumb"), self.lang),
        }.items() if v}
        seasons = {}
        for sp in d.get("seasonposter") or []:
            try:
                n = int(sp.get("season"))
            except (TypeError, ValueError):
                continue
            seasons.setdefault(n, []).append(sp)
        art["seasons"] = {n: _best(v, self.lang) for n, v in seasons.items()}
        return art
