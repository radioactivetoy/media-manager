from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field


class ProviderError(Exception):
    pass


@dataclass
class Match:
    provider: str
    id: str
    kind: str  # movie | tv
    title: str
    year: int | None = None
    overview: str = ""
    poster_url: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MovieMeta:
    provider: str
    id: str
    title: str
    year: int | None
    original_title: str = ""
    overview: str = ""
    tagline: str = ""
    genres: list[str] = field(default_factory=list)
    studios: list[str] = field(default_factory=list)
    runtime: int | None = None
    rating: float | None = None
    release_date: str = ""
    imdb_id: str = ""
    tmdb_id: str = ""
    poster_url: str | None = None
    fanart_url: str | None = None
    extra_art: dict[str, str] = field(default_factory=dict)  # clearlogo, clearart, banner, landscape
    collection: str = ""  # the saga it belongs to, e.g. "The Matrix Collection"
    collection_poster: str | None = None
    collection_fanart: str | None = None


@dataclass
class ShowMeta:
    provider: str
    id: str
    title: str
    year: int | None
    overview: str = ""
    genres: list[str] = field(default_factory=list)
    network: str = ""
    status: str = ""
    premiered: str = ""
    rating: float | None = None
    imdb_id: str = ""
    tmdb_id: str = ""
    tvdb_id: str = ""
    tvmaze_id: str = ""
    poster_url: str | None = None
    fanart_url: str | None = None
    season_posters: dict[int, str] = field(default_factory=dict)
    extra_art: dict[str, str] = field(default_factory=dict)


@dataclass
class EpisodeMeta:
    season: int
    episode: int
    title: str = ""
    overview: str = ""
    aired: str = ""
    rating: float | None = None
    still_url: str | None = None


def strip_html(text: str | None) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


def year_of(date: str | None) -> int | None:
    if date and len(date) >= 4 and date[:4].isdigit():
        return int(date[:4])
    return None


class Provider:
    name = "base"
    supports_movies = True
    supports_tv = True

    def search_movie(self, query: str, year: int | None = None) -> list[Match]:
        raise ProviderError(f"{self.name} cannot search movies")

    def search_tv(self, query: str, year: int | None = None) -> list[Match]:
        raise ProviderError(f"{self.name} cannot search TV shows")

    def movie(self, id: str) -> MovieMeta:
        raise NotImplementedError

    def show(self, id: str) -> ShowMeta:
        raise NotImplementedError

    def episode(self, show_id: str, season: int, episode: int) -> EpisodeMeta:
        raise NotImplementedError

    def episode_list(self, show_id: str) -> list[EpisodeMeta]:
        """Every episode the site knows for this show (for the missing-episodes check)."""
        raise ProviderError(f"{self.name} can't list a show's episodes.")

    def collection_parts(self, movie_id: str) -> tuple[str, list[dict]]:
        """The saga a movie belongs to and every movie in it: (name, [{id, title, year, released}])."""
        raise ProviderError(f"{self.name} has no sagas (collections).")

    def episode_by_date(self, show_id: str, date: str) -> EpisodeMeta | None:
        """For daily shows named by air date. Providers that cannot do it return None."""
        return None

    def image(self, url: str) -> bytes:
        raise NotImplementedError

    def art_options(self, kind: str, id: str) -> dict[str, list[dict]]:
        """Every image the site has for a title, by type (poster, fanart, banner, clearlogo, ...).
        Each item: {url, thumb, lang, likes}. Sites without an image list return {}."""
        return {}


def lang_list(language: str) -> list[str]:
    """'es-ES, en-US' -> ['es-ES', 'en-US']: the languages to use, best first."""
    out = [x.strip() for x in (language or "").split(",") if x.strip()]
    return out or ["en-US"]


def art_item(url, thumb=None, lang="", likes=0) -> dict:
    return {"url": url, "thumb": thumb or url, "lang": lang or "", "likes": likes or 0}
