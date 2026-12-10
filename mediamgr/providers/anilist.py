"""AniList (anilist.co): anime series and films, free, no key. Episodes keep their absolute numbers (season 1)."""
from __future__ import annotations

import re
from functools import lru_cache

from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta, strip_html
from .http import HttpMixin

API = "https://graphql.anilist.co"
FIELDS = """id idMal format episodes title { romaji english native } startDate { year month day }
  description(asHtml: false) coverImage { extraLarge large } bannerImage genres averageScore status
  studios(isMain: true) { nodes { name } }"""
SEARCH = "query($q: String, $formats: [MediaFormat]) { Page(perPage: 10) { media(search: $q, type: ANIME, format_in: $formats) { %s } } }" % FIELDS
ONE = "query($id: Int) { Media(id: $id, type: ANIME) { %s streamingEpisodes { title thumbnail } } }" % FIELDS
TV_FORMATS = ["TV", "TV_SHORT", "ONA", "OVA", "SPECIAL"]


def _title(m) -> str:
    t = m.get("title") or {}
    return t.get("english") or t.get("romaji") or t.get("native") or ""


def _date(d) -> str:
    d = d or {}
    return f"{d['year']:04d}-{d.get('month') or 1:02d}-{d.get('day') or 1:02d}" if d.get("year") else ""


class AniListProvider(HttpMixin, Provider):
    name = "anilist"

    def __init__(self):
        self._http = None
        self._media = lru_cache(maxsize=256)(self._fetch)

    def _query(self, query, variables):
        try:
            r = self._client().post(API, json={"query": query, "variables": variables})
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"anilist: cannot reach {API}: {e}") from e
        if r.status_code == 429:
            raise ProviderError("anilist: rate limited, try again in a minute")
        if r.status_code >= 400:
            raise ProviderError(f"anilist: HTTP {r.status_code}")
        return r.json().get("data") or {}

    def _search(self, query, year, formats, kind):
        rows = self._query(SEARCH, {"q": query, "formats": formats}).get("Page", {}).get("media", [])
        out = [Match("anilist", str(m["id"]), kind, _title(m), (m.get("startDate") or {}).get("year"),
                     strip_html(m.get("description"))[:400], (m.get("coverImage") or {}).get("large")) for m in rows]
        if year:
            out.sort(key=lambda m: m.year != year)
        return out

    def search_tv(self, query, year=None):
        return self._search(query, year, TV_FORMATS, "tv")

    def search_movie(self, query, year=None):
        return self._search(query, year, ["MOVIE"], "movie")

    def _fetch(self, id):
        m = self._query(ONE, {"id": int(id)}).get("Media")
        if not m:
            raise ProviderError(f"anilist: no anime {id}")
        return m

    def show(self, id):
        m = self._media(id)
        cover = m.get("coverImage") or {}
        return ShowMeta(provider="anilist", id=str(m["id"]), title=_title(m), year=(m.get("startDate") or {}).get("year"),
                        overview=strip_html(m.get("description")), genres=m.get("genres") or [],
                        network=", ".join(s["name"] for s in (m.get("studios") or {}).get("nodes", [])),
                        status=(m.get("status") or "").title(), premiered=_date(m.get("startDate")),
                        rating=(m["averageScore"] / 10) if m.get("averageScore") else None,
                        poster_url=cover.get("extraLarge") or cover.get("large"), fanart_url=m.get("bannerImage"))

    def movie(self, id):
        s = self.show(id)
        return MovieMeta(provider="anilist", id=s.id, title=s.title, year=s.year, overview=s.overview, genres=s.genres,
                         studios=[s.network] if s.network else [], rating=s.rating, release_date=s.premiered,
                         poster_url=s.poster_url, fanart_url=s.fanart_url)

    def episode(self, show_id, season, episode):
        m = self._media(show_id)
        if m.get("episodes") and episode > m["episodes"]:
            return EpisodeMeta(season=season, episode=episode)
        title, thumb = f"Episode {episode}", None
        for se in m.get("streamingEpisodes") or []:  # "Episode 3 - Killing Magic"
            mt = re.match(r"Episode\s+(\d+)\s*[-:]\s*(.+)", se.get("title") or "")
            if mt and int(mt.group(1)) == episode:
                title, thumb = mt.group(2).strip(), se.get("thumbnail")
                break
        return EpisodeMeta(season=season, episode=episode, title=title, still_url=thumb)
