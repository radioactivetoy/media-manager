from __future__ import annotations

import os

from ..config import Settings
from .base import EpisodeMeta, Match, MovieMeta, Provider, ProviderError, ShowMeta
from .fake import FakeProvider
from .tmdb import TMDBProvider
from .tvmaze import TVmazeProvider

__all__ = ["EpisodeMeta", "Match", "MovieMeta", "Provider", "ProviderError", "ShowMeta", "Providers"]


class Providers:
    """Picks which site answers movie and TV lookups, and routes detail calls back to the site a match came from."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: dict[str, Provider] = {}

    def get(self, name: str) -> Provider:
        if name not in self._cache:
            if name == "tmdb":
                self._cache[name] = TMDBProvider(self.settings.tmdb_api_key, self.settings.language)
            elif name == "tvmaze":
                self._cache[name] = TVmazeProvider()
            elif name == "fake":
                self._cache[name] = FakeProvider(os.environ.get("MM_FAKE_CATALOG"))
            else:
                raise ProviderError(f"unknown provider {name!r}")
        return self._cache[name]

    def reset(self):
        self._cache.clear()

    def for_kind(self, kind: str) -> Provider:
        choice = self.settings.provider
        if choice == "auto":
            if self.settings.tmdb_api_key:
                choice = "tmdb"
            elif kind == "tv":
                choice = "tvmaze"
            else:
                raise ProviderError("Movie lookups need a TMDB API key (free at themoviedb.org). Add it in Settings.")
        if choice == "tvmaze" and kind == "movie":
            if not self.settings.tmdb_api_key:
                raise ProviderError("TVmaze has no movies. Add a TMDB API key in Settings for movie lookups.")
            choice = "tmdb"
        return self.get(choice)

    def search(self, kind: str, query: str, year: int | None = None) -> list[Match]:
        p = self.for_kind(kind)
        return p.search_movie(query, year) if kind == "movie" else p.search_tv(query, year)
