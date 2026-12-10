"""Offline provider with a small built-in catalog, for tests and for trying the app without network or API keys."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
import struct
import zlib

from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta

MOVIES = [
    {"id": "m1", "title": "The Quiet Harbor", "year": 2019, "genres": ["Drama"], "runtime": 112,
     "overview": "A lighthouse keeper finds a message that changes a small town."},
    {"id": "m2", "title": "Neon Circuit", "year": 2023, "genres": ["Science Fiction", "Action"], "runtime": 128,
     "overview": "A courier races through a city run by rogue algorithms."},
    {"id": "m3", "title": "Neon Circuit", "year": 1987, "genres": ["Action"], "runtime": 95,
     "overview": "The original cult classic."},
    {"id": "m4", "title": "Paper Mountains", "year": 2021, "genres": ["Animation", "Family"], "runtime": 89,
     "overview": "Two origami climbers set out for the top of the desk."},
    {"id": "m5", "title": "Midnight Recipe: Part Two", "year": 2024, "genres": ["Comedy"], "runtime": 101,
     "overview": "The chefs return for one more impossible dinner."},
]

SHOWS = [
    {"id": "s1", "title": "Starfall Station", "year": 2020, "genres": ["Science Fiction"], "network": "Orbit TV",
     "overview": "Life aboard a failing space station.", "seasons": {1: 8, 2: 8}},
    {"id": "s2", "title": "The Garden Detectives", "year": 2018, "genres": ["Crime", "Comedy"], "network": "Green Channel",
     "overview": "Retired botanists solve neighbourhood mysteries.", "seasons": {1: 6, 2: 6, 3: 6}},
    {"id": "s3", "title": "Lowtide", "year": 2022, "genres": ["Mystery"], "network": "Coast+",
     "overview": "Bodies wash up only when the tide is lowest.", "seasons": {1: 10}},
]

EPISODE_TITLES = ["Pilot", "Signals", "The Long Night", "Undertow", "Echoes", "Fault Lines", "Homecoming", "Finale",
                  "Roots", "Last Light"]


def _tokens(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z0-9]+", s.lower())) - {"the", "a", "an", "part", "of"}


def _score(query: str, title: str) -> float:
    q, t = _tokens(query), _tokens(title)
    return len(q & t) / max(len(q | t), 1)


def solid_png(rgb: tuple[int, int, int], w: int = 40, h: int = 60) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


COLLECTIONS = {"The Matrix": "The Matrix Collection", "Toy Story 3": "Toy Story Collection", "Dune": "Dune Collection",
               "Blade Runner 2049": "Blade Runner Collection", "The Godfather": "The Godfather Collection"}


SAGA_EXTRA = {"The Matrix Collection": [("The Matrix Reloaded", 2003), ("The Matrix Revolutions", 2003)],
              "Toy Story Collection": [("Toy Story", 1995), ("Toy Story 2", 1999)],
              "Dune Collection": [("Dune: Part Two", 2024)]}


class FakeProvider(Provider):
    """Catalog = built-in demo titles, or a JSON file {"movies": [...], "shows": [...]} (see tools/catalog_from_expected.py)."""
    name = "fake"

    def __init__(self, catalog_path: str | None = None):
        self.movies, self.shows = MOVIES, SHOWS
        if catalog_path and Path(catalog_path).is_file():
            data = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
            self.movies = data.get("movies", [])
            self.shows = data.get("shows", [])
            for sh in self.shows:  # JSON keys are strings
                sh["seasons"] = {int(k): v for k, v in sh.get("seasons", {}).items()}

    def _search(self, catalog, kind, query, year):
        scored = [(max(_score(query, t) for t in [x["title"], *x.get("aka", [])]), x) for x in catalog]
        scored = [(s + (0.5 if year and x["year"] == year else 0), x) for s, x in scored if s > 0]
        scored.sort(key=lambda p: -p[0])
        return [Match("fake", x["id"], kind, x["title"], x["year"], x.get("overview", ""), None)
                for _, x in scored]

    def search_movie(self, query, year=None):
        return self._search(self.movies, "movie", query, year)

    def search_tv(self, query, year=None):
        return self._search(self.shows, "tv", query, year)

    def movie(self, id):
        x = next((m for m in self.movies if m["id"] == id), None)
        if not x:
            raise ProviderError(f"fake: no movie {id}")
        return MovieMeta(provider="fake", id=id, title=x["title"], year=x["year"], overview=x.get("overview", ""),
                         genres=x.get("genres", []), runtime=x.get("runtime"), rating=7.1, release_date=f"{x['year']}-05-01",
                         imdb_id=f"tt00{id}", poster_url=f"fake://{id}/poster", fanart_url=f"fake://{id}/fanart",
                         collection=x.get("collection") or COLLECTIONS.get(x["title"], ""),
                         collection_poster=f"fake://{id}/collection-poster" if (x.get("collection") or COLLECTIONS.get(x["title"])) else None)

    def show(self, id):
        x = next((s for s in self.shows if s["id"] == id), None)
        if not x:
            raise ProviderError(f"fake: no show {id}")
        return ShowMeta(provider="fake", id=id, title=x["title"], year=x["year"], overview=x.get("overview", ""),
                        genres=x.get("genres", []), network=x.get("network", ""), status="Running", premiered=f"{x['year']}-01-10",
                        rating=8.0, poster_url=f"fake://{id}/poster", fanart_url=f"fake://{id}/fanart",
                        season_posters={n: f"fake://{id}/season{n}" for n in x["seasons"]})

    def collection_parts(self, movie_id):
        m = self.movie(movie_id)
        if not m.collection:
            return "", []
        parts = [{"id": x["id"], "title": x["title"], "year": x["year"], "released": f"{x['year']}-05-01"}
                 for x in self.movies if (x.get("collection") or COLLECTIONS.get(x["title"])) == m.collection]
        have = {(p["title"], p["year"]) for p in parts}
        parts += [{"id": f"{m.collection}:{t}", "title": t, "year": y, "released": f"{y}-05-01"}
                  for t, y in SAGA_EXTRA.get(m.collection, []) if (t, y) not in have]
        return m.collection, sorted(parts, key=lambda p: p["year"] or 0)

    def episode_list(self, show_id):
        x = next((s for s in self.shows if s["id"] == show_id), None)
        if not x:
            raise ProviderError(f"fake: no show {show_id}")
        return [self.episode(show_id, int(sn), e) for sn, n in x["seasons"].items() for e in range(1, n + 1)]

    def episode(self, show_id, season, episode):
        x = next((s for s in self.shows if s["id"] == show_id), None)
        if not x or episode > x["seasons"].get(season, 0):
            return EpisodeMeta(season=season, episode=episode)
        titles = x.get("episode_titles", {}).get(f"{season}x{episode}")
        return EpisodeMeta(season=season, episode=episode, title=titles or EPISODE_TITLES[(episode - 1) % len(EPISODE_TITLES)],
                           overview=f"Episode {episode} of season {season}.", aired=f"{x['year'] + season - 1}-02-{episode:02d}",
                           still_url=f"fake://{show_id}/s{season}e{episode}")

    def art_options(self, kind, id):
        out = {t: [{"url": f"fake://{id}/{t}?v={v}", "thumb": f"fake://{id}/{t}?v={v}", "lang": "en", "likes": 3 - v}
                   for v in (1, 2, 3)] for t in ("poster", "fanart")}
        return out

    def image(self, url):
        h = zlib.crc32(url.encode())
        return solid_png((h & 255, (h >> 8) & 255, (h >> 16) & 255))

    def episode_by_date(self, show_id, date):
        x = next((s for s in self.shows if s["id"] == show_id), None)
        hit = (x or {}).get("dates", {}).get(date)
        if not hit:
            return None
        season, episode = hit
        return EpisodeMeta(season=season, episode=episode, title=f"Episode for {date}", aired=date)
