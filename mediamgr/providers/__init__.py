from __future__ import annotations

import copy
import os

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

    def movie(self, site: str, id: str) -> MovieMeta:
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

    def show(self, site: str, id: str) -> ShowMeta:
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
