from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from ..config import Settings
from .anilist import AniListProvider
from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta
from .fake import FakeProvider
from .fanart import FanartTV
from .omdb import OMDbProvider
from .tmdb import TMDBProvider
from .trakt import TraktProvider
from .tvdb import TVDBProvider
from .tvmaze import TVmazeProvider

__all__ = ["EpisodeMeta", "Match", "MovieMeta", "Provider", "ProviderError", "ShowMeta", "Providers", "SITES"]

# name: (label, movies?, tv?, settings field holding its key or None, where to get a key)
SITES = {
    "tmdb": ("TMDB", True, True, "tmdb_api_key", "https://www.themoviedb.org/settings/api"),
    "tvdb": ("TheTVDB", True, True, "tvdb_api_key", "https://thetvdb.com/api-information"),
    "tvmaze": ("TVmaze", False, True, None, "https://www.tvmaze.com/api"),
    "trakt": ("Trakt", True, True, "trakt_client_id", "https://trakt.tv/oauth/applications"),
    "omdb": ("OMDb (IMDb data)", True, True, "omdb_api_key", "https://www.omdbapi.com/apikey.aspx"),
    "anilist": ("AniList (anime)", True, True, None, "https://anilist.co"),
    "fake": ("Offline demo catalog", True, True, None, ""),
}
AUTO_ORDER = {"movie": ["tmdb", "tvdb", "trakt", "omdb"], "tv": ["tmdb", "tvdb", "tvmaze"]}


class Providers:
    """Picks which site answers movie and TV lookups, routes detail calls back to the site a match came from,
    and adds Fanart.tv artwork when a key is set."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: dict[str, Provider] = {}
        self._fanart: FanartTV | None = None

    def get(self, name: str) -> Provider:
        s = self.settings
        if name not in self._cache:
            makers = {
                "tmdb": lambda: TMDBProvider(s.tmdb_api_key, s.language),
                "tvdb": lambda: TVDBProvider(s.tvdb_api_key, s.tvdb_pin, s.language),
                "tvmaze": TVmazeProvider,
                "trakt": lambda: TraktProvider(s.trakt_client_id),
                "omdb": lambda: OMDbProvider(s.omdb_api_key),
                "anilist": AniListProvider,
                "fake": lambda: FakeProvider(os.environ.get("MM_FAKE_CATALOG")),
            }
            if name not in makers:
                raise ProviderError(f"unknown site {name!r}")
            self._cache[name] = makers[name]()
        return self._cache[name]

    def reset(self):
        self._cache.clear()
        self._fanart = None

    def configured(self, name: str) -> bool:
        field = SITES[name][3]
        return not field or bool(getattr(self.settings, field))

    def sites(self) -> list[dict]:
        return [{"id": k, "label": v[0], "movies": v[1], "tv": v[2], "needs_key": bool(v[3]), "ready": self.configured(k),
                 "key_url": v[4]} for k, v in SITES.items() if k != "fake" or self.settings.provider == "fake"
                or os.environ.get("MM_FAKE_CATALOG")]

    def choice(self, kind: str) -> str:
        s = self.settings
        if s.provider != "auto":
            choice = s.provider
        else:
            choice = s.movie_provider if kind == "movie" else s.tv_provider
        if choice == "auto":
            for name in AUTO_ORDER[kind]:
                if self.configured(name):
                    return name
            if os.environ.get("MM_FAKE_CATALOG"):
                return "fake"  # demo mode: offline catalog until a real key is added
            raise ProviderError("Movie lookups need a key for TMDB, TheTVDB, Trakt or OMDb. Add one in Settings.")
        if kind == "movie" and not SITES.get(choice, ("", True))[1]:
            raise ProviderError(f"{SITES[choice][0]} has no movies. Pick another movie site in Settings.")
        return choice

    def for_kind(self, kind: str, site: str | None = None) -> Provider:
        return self.get(site or self.choice(kind))

    def search(self, kind: str, query: str, year: int | None = None, site: str | None = None) -> list[Match]:
        p = self.for_kind(kind, site)
        return p.search_movie(query, year) if kind == "movie" else p.search_tv(query, year)

    # ---------------------------------------------------------- details + artwork
    @property
    def fanart(self) -> FanartTV | None:
        if self.settings.fanart_api_key and self._fanart is None:
            self._fanart = FanartTV(self.settings.fanart_api_key, self.settings.language)
        return self._fanart if self.settings.fanart_api_key else None

    # ---------------------------------------------------------- artwork choices
    @property
    def _choices_file(self) -> Path:
        return Path(self.settings.config_dir) / "artwork.json"

    def art_choices(self, kind: str, site: str, id: str) -> dict[str, str]:
        try:
            return json.loads(self._choices_file.read_text()).get(f"{site}:{kind}:{id}", {})
        except (OSError, ValueError):
            return {}

    def set_art_choice(self, kind: str, site: str, id: str, art_type: str, url: str | None) -> dict[str, str]:
        """Remember which image to use for one title (url None goes back to the automatic pick)."""
        if url is not None:
            allowed = {o["url"] for o in self.art_options(kind, site, id)["options"].get(art_type, [])}
            if url not in allowed:
                raise ProviderError("That image is not one of the options for this title.")
        try:
            data = json.loads(self._choices_file.read_text())
        except (OSError, ValueError):
            data = {}
        key = f"{site}:{kind}:{id}"
        entry = data.setdefault(key, {})
        if url is None:
            entry.pop(art_type, None)
        else:
            entry[art_type] = url
        if not entry:
            data.pop(key)
        self._choices_file.parent.mkdir(parents=True, exist_ok=True)
        self._choices_file.write_text(json.dumps(data, indent=1))
        return entry

    @staticmethod
    def _apply(meta, choices: dict[str, str]):
        if not choices:
            return meta
        meta.extra_art = dict(meta.extra_art)
        if hasattr(meta, "season_posters"):
            meta.season_posters = dict(meta.season_posters)
        for t, url in choices.items():
            if t == "poster":
                meta.poster_url = url
            elif t == "fanart":
                meta.fanart_url = url
            elif t.startswith("season") and t[6:].isdigit() and hasattr(meta, "season_posters"):
                meta.season_posters[int(t[6:])] = url
            else:
                meta.extra_art[t] = url
        return meta

    @staticmethod
    def _current(meta) -> dict[str, str]:
        cur = {"poster": meta.poster_url, "fanart": meta.fanart_url, **meta.extra_art}
        for n, u in (getattr(meta, "season_posters", None) or {}).items():
            cur[f"season{n}"] = u
        return {k: v for k, v in cur.items() if v}

    def art_options(self, kind: str, site: str, id: str) -> dict:
        """All images found for a title on its site and on Fanart.tv, by type, with the automatic pick first."""
        base = self._movie_base(site, id) if kind == "movie" else self._show_base(site, id)
        opts: dict[str, list[dict]] = {}
        seen: set[str] = set()

        def add(t, item, source):
            if item.get("url") and item["url"] not in seen:
                seen.add(item["url"])
                opts.setdefault(t, []).append({**item, "source": source})

        for t, url in self._current(base).items():
            add(t, {"url": url, "thumb": url, "lang": "", "likes": 0, "auto": True}, SITES[site][0])
        errors = []
        try:
            for t, items in self.get(site).art_options(kind, id).items():
                for it in items:
                    add(t, it, SITES[site][0])
        except ProviderError as e:
            errors.append(str(e))
        if self.fanart and site != "fake":
            try:
                for t, items in self.fanart.all_art(kind, base.tmdb_id, base.imdb_id, getattr(base, "tvdb_id", "")).items():
                    for it in items:
                        add(t, it, "Fanart.tv")
            except ProviderError as e:
                errors.append(str(e))
        return {"options": opts, "chosen": self.art_choices(kind, site, id), "errors": errors}

    # ---------------------------------------------------------- metadata with artwork
    def movie(self, site: str, id: str) -> MovieMeta:
        return self._apply(self._movie_base(site, id), self.art_choices("movie", site, id))

    def show(self, site: str, id: str) -> ShowMeta:
        return self._apply(self._show_base(site, id), self.art_choices("tv", site, id))

    def _movie_base(self, site: str, id: str) -> MovieMeta:
        m = copy.copy(self.get(site).movie(id))
        if self.fanart and site != "fake":
            try:
                art = self.fanart.movie_art(m.tmdb_id, m.imdb_id)
            except ProviderError:
                art = {}
            m.poster_url = m.poster_url or art.pop("poster", None)
            m.fanart_url = m.fanart_url or art.pop("fanart", None)
            art.pop("poster", None), art.pop("fanart", None)
            m.extra_art = {**art, **m.extra_art}
        return m

    def art_status(self, kind: str, meta) -> str | None:
        """Plain-language reason when artwork is missing or limited, for the Details view."""
        if meta.provider == "fake":
            return ("The offline demo catalog has no real pictures, so placeholders are shown. Fanart.tv is not asked "
                    "either. Pick a real site in Settings (TVmaze needs no key; TMDB is free) to get artwork.")
        if not self.settings.fanart_api_key:
            return None if meta.poster_url else f"{SITES[meta.provider][0]} has no poster for this title."
        key_ids = (meta.tmdb_id or meta.imdb_id) if kind == "movie" else meta.tvdb_id
        if not key_ids:
            need = "a TMDB or IMDb id" if kind == "movie" else "a TheTVDB id"
            return f"Fanart.tv needs {need}, and {SITES[meta.provider][0]} did not give one for this title."
        try:
            art = self.fanart.movie_art(meta.tmdb_id, meta.imdb_id) if kind == "movie" else self.fanart.show_art(meta.tvdb_id)
        except ProviderError as e:
            return f"Fanart.tv failed: {e}"
        if not any(v for k, v in art.items() if k != "seasons") and not art.get("seasons"):
            return "Fanart.tv has no artwork for this title."
        return None

    def check(self, site: str) -> dict:
        """Try one cheap real request with the saved key."""
        probes = {
            "tmdb": lambda p: p.search_movie("The Matrix", 1999),
            "tvdb": lambda p: p.search_tv("Breaking Bad"),
            "tvmaze": lambda p: p.search_tv("Breaking Bad"),
            "trakt": lambda p: p.search_tv("Breaking Bad"),
            "omdb": lambda p: p.search_movie("The Matrix", 1999),
            "anilist": lambda p: p.search_tv("Frieren"),
        }
        try:
            if site == "fanart":
                if not self.settings.fanart_api_key:
                    return {"ok": False, "message": "no key saved"}
                self.fanart._get.cache_clear()
                art = self.fanart.show_art("81189")  # Breaking Bad
                return {"ok": bool(art.get("poster") or art.get("fanart")), "message": "works" if art.get("poster") else "answered, but returned no images"}
            if not self.configured(site):
                return {"ok": False, "message": "no key saved"}
            hits = probes[site](self.get(site))
            return {"ok": bool(hits), "message": "works" if hits else "answered, but found nothing"}
        except ProviderError as e:
            return {"ok": False, "message": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"{type(e).__name__}: {e}"}

    def _show_base(self, site: str, id: str) -> ShowMeta:
        sh = copy.copy(self.get(site).show(id))
        if self.fanart and site != "fake":
            try:
                art = self.fanart.show_art(sh.tvdb_id)
            except ProviderError:
                art = {}
            seasons = art.pop("seasons", {})
            sh.season_posters = {**seasons, **sh.season_posters}
            sh.poster_url = sh.poster_url or art.pop("poster", None)
            sh.fanart_url = sh.fanart_url or art.pop("fanart", None)
            art.pop("poster", None), art.pop("fanart", None)
            sh.extra_art = {**art, **sh.extra_art}
        return sh
