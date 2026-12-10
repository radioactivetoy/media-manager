"""TVmaze (tvmaze.com): TV shows only, free, no API key."""
from __future__ import annotations

from functools import lru_cache

from .base import art_item, EpisodeMeta, Match, Provider, ShowMeta, strip_html, year_of
from .http import HttpMixin

API = "https://api.tvmaze.com"


class TVmazeProvider(HttpMixin, Provider):
    name = "tvmaze"
    supports_movies = False

    def __init__(self):
        self._http = None
        self.show = lru_cache(maxsize=256)(self._show)
        self.episode = lru_cache(maxsize=2048)(self._episode)

    def search_tv(self, query, year=None):
        data = self._get_json(f"{API}/search/shows", params={"q": query})
        matches = []
        for r in data:
            s = r["show"]
            matches.append(Match("tvmaze", str(s["id"]), "tv", s.get("name", ""), year_of(s.get("premiered")),
                                 strip_html(s.get("summary")), (s.get("image") or {}).get("medium")))
        if year:  # put shows that premiered that year first
            matches.sort(key=lambda m: m.year != year)
        return matches[:10]

    def _show(self, id):
        s = self._get_json(f"{API}/shows/{id}", params={"embed[]": ["seasons", "images"]})
        emb = s.get("_embedded", {})
        fanart = None
        for img in emb.get("images", []):
            if img.get("type") == "background":
                fanart = img["resolutions"]["original"]["url"]
                if img.get("main"):
                    break
        ext = s.get("externals") or {}
        return ShowMeta(
            provider="tvmaze", id=str(s["id"]), title=s.get("name", ""), year=year_of(s.get("premiered")),
            overview=strip_html(s.get("summary")), genres=s.get("genres", []),
            network=((s.get("network") or s.get("webChannel") or {}).get("name") or ""), status=s.get("status", ""),
            premiered=s.get("premiered") or "", rating=(s.get("rating") or {}).get("average"),
            imdb_id=ext.get("imdb") or "", tvdb_id=str(ext.get("thetvdb") or ""), tvmaze_id=str(s["id"]),
            poster_url=(s.get("image") or {}).get("original"), fanart_url=fanart,
            season_posters={x["number"]: x["image"]["original"] for x in emb.get("seasons", []) if x.get("image")},
        )

    def lookup(self, tvdb_id: str = "", imdb_id: str = "") -> str:
        """TVmaze id of a show known by its TheTVDB or IMDb id ('' when TVmaze doesn't have it)."""
        for key, val in (("thetvdb", tvdb_id), ("imdb", imdb_id)):
            if val:
                s = self._get_json(f"{API}/lookup/shows", params={key: val}, allow_404=True)
                if s and s.get("id"):
                    return str(s["id"])
        return ""

    def art_options(self, kind, id):
        if kind != "tv":
            return {}
        out: dict[str, list[dict]] = {}
        for img in self._get_json(f"{API}/shows/{id}/images") or []:
            t = {"poster": "poster", "background": "fanart", "banner": "banner"}.get(img.get("type"))
            res = img.get("resolutions") or {}
            url = (res.get("original") or {}).get("url")
            if t and url:
                out.setdefault(t, []).append(art_item(url, (res.get("medium") or {}).get("url"), likes=1 if img.get("main") else 0))
        return out

    def _episode(self, show_id, season, episode):
        e = self._get_json(f"{API}/shows/{show_id}/episodebynumber", params={"season": season, "number": episode}, allow_404=True)
        if not e:
            return EpisodeMeta(season=season, episode=episode)
        return EpisodeMeta(season=season, episode=episode, title=e.get("name", ""), overview=strip_html(e.get("summary")),
                           aired=e.get("airdate") or "", rating=(e.get("rating") or {}).get("average"),
                           still_url=(e.get("image") or {}).get("original"))

    def episode_list(self, show_id):
        data = self._get_json(f"{API}/shows/{show_id}/episodes", params={"specials": "1"}) or []
        return [EpisodeMeta(season=e.get("season") or 0, episode=e.get("number") or 0, title=e.get("name") or "",
                            aired=e.get("airdate") or "") for e in data if e.get("number")]

    def episode_by_date(self, show_id, date):
        data = self._get_json(f"{API}/shows/{show_id}/episodesbydate", params={"date": date}, allow_404=True)
        if not data:
            return None
        e = data[0]
        return EpisodeMeta(season=e.get("season") or 0, episode=e.get("number") or 0, title=e.get("name", ""),
                           overview=strip_html(e.get("summary")), aired=e.get("airdate") or date,
                           still_url=(e.get("image") or {}).get("original"))
