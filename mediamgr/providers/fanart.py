"""Fanart.tv: extra artwork (posters, backgrounds, logos, clear art) keyed by TMDB/IMDb id (movies) or TVDB id (TV).
Not a search site: it fills in or improves the images of whatever site matched the title."""
from __future__ import annotations

from functools import lru_cache

from .http import HttpMixin

API = "https://webservice.fanart.tv/v3"


def _rank(langs):
    """Your languages in order, then textless ('00'), then the rest; most liked first within each."""
    def key(i):
        lang = i.get("lang") or "00"
        pos = langs.index(lang) if lang in langs else (len(langs) if lang == "00" else len(langs) + 1)
        return (pos, -int(i.get("likes") or 0))
    return key


def _best(items, langs=("en",)):
    items = sorted((i for i in items or [] if i.get("url")), key=_rank(list(langs)))
    return items[0]["url"] if items else None


MOVIE_TYPES = {"poster": ["movieposter"], "fanart": ["moviebackground"], "clearlogo": ["hdmovielogo", "movielogo"],
               "clearart": ["hdmovieclearart", "movieart"], "banner": ["moviebanner"], "landscape": ["moviethumb"]}
SHOW_TYPES = {"poster": ["tvposter"], "fanart": ["showbackground"], "clearlogo": ["hdtvlogo", "clearlogo"],
              "clearart": ["hdclearart", "clearart"], "banner": ["tvbanner"], "landscape": ["tvthumb"]}


def _preview(url: str) -> str:
    return url.replace("assets.fanart.tv/fanart/", "assets.fanart.tv/preview/")


class FanartTV(HttpMixin):
    name = "fanart"

    def __init__(self, api_key: str, language: str = "en-US"):
        from .base import lang_list
        self.api_key = api_key
        self.lang = list(dict.fromkeys(x[:2] for x in lang_list(language)))  # in order of preference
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

    def all_art(self, kind: str, tmdb_id: str = "", imdb_id: str = "", tvdb_id: str = "") -> dict[str, list[dict]]:
        """Every Fanart.tv image for a title, best first (your language, then most liked)."""
        key = (tmdb_id or imdb_id) if kind == "movie" else tvdb_id
        if not key:
            return {}
        d = self._get(f"/movies/{key}" if kind == "movie" else f"/tv/{key}")
        out: dict[str, list[dict]] = {}
        for t, names in (MOVIE_TYPES if kind == "movie" else SHOW_TYPES).items():
            rows = [i for n in names for i in d.get(n) or [] if i.get("url")]
            rows.sort(key=_rank(self.lang))
            if rows:
                out[t] = [{"url": i["url"], "thumb": _preview(i["url"]), "lang": i.get("lang") or "",
                           "likes": int(i.get("likes") or 0)} for i in rows]
        if kind == "tv":
            for sp in sorted(d.get("seasonposter") or [], key=_rank(self.lang)):
                try:
                    n = int(sp.get("season"))
                except (TypeError, ValueError):
                    continue
                if sp.get("url"):
                    out.setdefault(f"season{n}", []).append({"url": sp["url"], "thumb": _preview(sp["url"]),
                                                             "lang": sp.get("lang") or "", "likes": int(sp.get("likes") or 0)})
        return out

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
