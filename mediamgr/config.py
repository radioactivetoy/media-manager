"""Settings come from environment variables, overridable by /config/settings.json (edited from the UI)."""
from __future__ import annotations

import json
import re
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

VALID_MODES = ("move", "copy", "hardlink")
SECRET_FIELDS = ("tmdb_api_key", "tvdb_api_key", "tvdb_pin", "omdb_api_key", "trakt_client_id", "fanart_api_key",
                 "torrent_password")
TORRENT_CLIENTS = ("", "qbittorrent", "transmission")
MOVIE_SITES = ("auto", "tmdb", "tvdb", "trakt", "omdb", "anilist", "fake")
TV_SITES = ("auto", "tmdb", "tvdb", "tvmaze", "trakt", "omdb", "anilist", "fake")


FOLDER_KINDS = ("unsorted", "movies", "tv")
KIND_NAMES = {"unsorted": "Unsorted", "movies": "Movies", "tv": "TV shows"}


def _split(value: str) -> list[str]:
    return [p.strip() for p in value.split(",") if p.strip()]


@dataclass
class Settings:
    source_dirs: list[str] = field(default_factory=lambda: ["/media/incoming"])
    movies_dir: str = "/media/movies"
    tv_dir: str = "/media/tv"
    # Named folders, each Unsorted (incoming), Movies or TV shows: [{name, path, kind}]. Empty = built from the three
    # fields above (and their MM_* variables), so older setups keep working.
    folders: list[dict] = field(default_factory=list)
    config_dir: str = "/config"
    # move: rename in place / move across disks. hardlink: keeps the torrent seeding, falls back to copy across disks.
    mode: str = "move"
    provider: str = "auto"  # legacy/global override: anything but auto forces that site for both kinds
    movie_provider: str = "auto"
    tv_provider: str = "auto"
    tmdb_api_key: str = ""
    tvdb_api_key: str = ""
    tvdb_pin: str = ""
    omdb_api_key: str = ""
    trakt_client_id: str = ""
    fanart_api_key: str = ""  # optional: extra artwork (logos, clear art, banners) for any site
    language: str = "en-US"
    write_nfo: bool = True
    download_images: bool = True
    read_media_info: bool = True  # read resolution, codecs and audio/subtitle tracks from the video files
    naming_preset: str = "standard"  # which preset the two templates below came from ("" = edited by hand)
    custom_presets: list[dict] = field(default_factory=list)  # [{id, name, movie, episode}] saved by the user
    movie_template: str = "{title} ({year})/{title} ({year})"
    episode_template: str = "{show} ({year})/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}"
    # Automatic sorting (watch folders are switched on per folder in `folders`; torrents by tag)
    watch_minutes: int = 5  # how often watch folders and the torrent client are checked
    auto_min_score: int = 90  # only matches at least this sure (percent) are sorted without you
    auto_mode: str = ""  # "" = the default action above
    auto_movies_to: str = ""  # library name or path, needed when there are several
    auto_tv_to: str = ""
    torrent_client: str = ""  # "", qbittorrent or transmission
    torrent_url: str = ""
    torrent_user: str = ""
    torrent_password: str = ""
    torrent_tag: str = "mediamgr"  # only finished torrents with this tag (qBittorrent) or label (Transmission)
    torrent_done_tag: str = "mediamgr-sorted"
    torrent_check_tag: str = "mediamgr-check"  # something in it needs you
    torrent_path_map: str = ""  # client path=container path, when the client sees the downloads elsewhere
    torrent_mode: str = "hardlink"  # keeps seeding
    # Search feeds you set up yourself: [{name, url, apikey, kind: torznab|rss}]. None are built in.
    feeds: list = field(default_factory=list)
    cache_days: int = 30  # forget scans and lookups not used for this many days (0 = keep until sorted or cleared)
    cleanup_sources: bool = True  # after a move, remove the download folder once only release junk is left in it
    min_video_mb: int = 0  # ignore videos smaller than this (0 = keep all; samples are skipped by name anyway)

    def folder_list(self) -> list[dict]:
        if self.folders:
            return [dict(f) for f in self.folders]
        out = [{"name": "Incoming" if len(self.source_dirs) == 1 else f"Incoming: {Path(d).name}", "path": d,
                "kind": "unsorted"} for d in self.source_dirs]
        if self.movies_dir:
            out.append({"name": "Movies", "path": self.movies_dir, "kind": "movies"})
        if self.tv_dir:
            out.append({"name": "TV shows", "path": self.tv_dir, "kind": "tv"})
        return out

    def dirs(self, kind: str | None = None) -> list[str]:
        return [f["path"] for f in self.folder_list() if kind is None or f["kind"] == kind]

    def find_folder(self, name_or_path: str, kind: str) -> str:
        """A folder of this kind by its name (any case) or path; the path as given when nothing matches."""
        for f in self.folder_list():
            if f["kind"] == kind and (f["name"].lower() == name_or_path.lower() or f["path"] == name_or_path):
                return f["path"]
        return name_or_path

    @property
    def settings_file(self) -> Path:
        return Path(self.config_dir) / "settings.json"

    def public(self) -> dict:
        data = asdict(self)
        data["folders"] = self.folder_list()
        for k in SECRET_FIELDS:
            data[k] = "set" if data[k] else ""
        data["feeds"] = [{**f, "apikey": "set" if f.get("apikey") else ""} for f in self.feeds]
        return data

    def save(self) -> None:
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("provider", None)  # MM_PROVIDER is an environment-only override; never pin it in the file
        self.settings_file.write_text(json.dumps(data, indent=2))
        try:
            os.chmod(self.settings_file, 0o600)  # holds API keys
        except OSError:
            pass

    def update(self, changes: dict) -> None:
        """Check every change first and apply them only if all are valid, so a rejected form leaves the running
        settings exactly as they were (they would otherwise differ from settings.json until the next restart)."""
        import copy
        trial = copy.deepcopy(self)
        trial._apply(changes)
        self.__dict__.update(trial.__dict__)

    def _apply(self, changes: dict) -> None:
        for key, value in changes.items():
            if key not in self.__dataclass_fields__ or key == "config_dir":
                continue
            if key in SECRET_FIELDS and value in ("set", None):
                continue  # UI echoes the masked value back
            if key == "movie_provider" and value not in MOVIE_SITES or key == "tv_provider" and value not in TV_SITES:
                raise ValueError(f"unknown site {value!r}")
            if key == "mode" and value not in VALID_MODES:
                raise ValueError(f"mode must be one of {VALID_MODES}")
            if key in ("movie_template", "episode_template"):
                from .naming import check_template
                check_template("movie" if key == "movie_template" else "episode", value)
            if key == "custom_presets":
                from .naming import check_template
                if not isinstance(value, list):
                    raise ValueError("custom_presets must be a list")
                clean = []
                for p in value:
                    name = str(p.get("name") or "").strip()
                    if not name:
                        raise ValueError("A preset needs a name.")
                    check_template("movie", p.get("movie", "")), check_template("episode", p.get("episode", ""))
                    clean.append({"id": str(p.get("id") or "custom-" + re.sub(r"\W+", "-", name.lower()).strip("-")),
                                  "name": name, "movie": p["movie"], "episode": p["episode"]})
                value = clean
            if key == "language":
                value = ",".join(x.strip() for x in str(value or "").split(",") if x.strip()) or "en-US"
            if key == "cache_days":
                try:
                    value = max(0, int(value))
                except (TypeError, ValueError):
                    raise ValueError("Keep cache for must be a number of days (0 = until sorted or cleared).")
            if key in ("auto_mode", "torrent_mode") and value and value not in VALID_MODES:
                raise ValueError(f"mode must be one of {VALID_MODES}")
            if key == "torrent_client" and (value or "") not in TORRENT_CLIENTS:
                raise ValueError("The torrent client must be qBittorrent or Transmission.")
            if key in ("watch_minutes", "auto_min_score"):
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{key} must be a number") from None
                value = max(1, min(value, 1440)) if key == "watch_minutes" else max(50, min(value, 100))
            if key in ("torrent_tag", "torrent_done_tag", "torrent_check_tag"):
                value = str(value or "").strip().replace(",", "")
                if key == "torrent_tag" and not value:
                    raise ValueError("The torrent tag can't be empty.")
            if key == "feeds":
                value = _clean_feeds(value, self.feeds)
            if key == "folders":
                value = _clean_folders(value)
                # The single-folder fields follow the list, for anything that still reads them.
                self.source_dirs = [f["path"] for f in value if f["kind"] == "unsorted"]
                self.movies_dir = next((f["path"] for f in value if f["kind"] == "movies"), "")
                self.tv_dir = next((f["path"] for f in value if f["kind"] == "tv"), "")
            if key == "source_dirs" and isinstance(value, str):
                value = _split(value)
            setattr(self, key, value)


def _clean_feeds(value, current: list) -> list[dict]:
    from .feeds import FEED_KINDS
    if not isinstance(value, list):
        raise ValueError("feeds must be a list")
    out, names = [], set()
    for f in value:
        url = str(f.get("url") or "").strip()
        if not url:
            continue  # an empty row in the form
        if not url.startswith(("http://", "https://")):
            raise ValueError("A feed address must start with http:// or https://")
        name = str(f.get("name") or "").strip() or re.sub(r"^https?://", "", url).split("/")[0]
        if name.lower() in names:
            raise ValueError(f"Two feeds are called {name!r}; give each its own name.")
        names.add(name.lower())
        kind = f.get("kind") or "torznab"
        if kind not in FEED_KINDS:
            raise ValueError("A feed is Torznab or RSS.")
        key = f.get("apikey") or ""
        if key == "set":  # the UI echoes the mask back: keep the saved key of the feed with this name
            key = next((c.get("apikey", "") for c in current if c.get("name", "").lower() == name.lower()), "")
        out.append({"name": name, "url": url, "apikey": key, "kind": kind})
    return out


def _clean_folders(value) -> list[dict]:
    if not isinstance(value, list):
        raise ValueError("folders must be a list")
    out, seen, names = [], set(), set()
    for f in value:
        path = str(f.get("path") or "").strip().rstrip("/\\") or ("/" if str(f.get("path") or "").strip() else "")
        if not path:
            continue  # an empty row in the form
        kind = f.get("kind") or "unsorted"
        if kind not in FOLDER_KINDS:
            raise ValueError(f"A folder must be Unsorted, Movies or TV shows, not {kind!r}.")
        if path in seen:
            raise ValueError(f"{path} is listed twice.")
        seen.add(path)
        name = str(f.get("name") or "").strip() or Path(path).name or path
        if name.lower() in names:
            raise ValueError(f"Two folders are called {name!r}; give each its own name.")
        names.add(name.lower())
        out.append({"name": name, "path": path, "kind": kind, "watch": bool(f.get("watch")) and kind == "unsorted"})
    if not out:
        raise ValueError("Add at least one folder.")
    return out


def load_settings() -> Settings:
    env = os.environ
    s = Settings()
    if env.get("MM_SOURCE_DIRS"):
        s.source_dirs = _split(env["MM_SOURCE_DIRS"])
    s.movies_dir = env.get("MM_MOVIES_DIR", s.movies_dir)
    s.tv_dir = env.get("MM_TV_DIR", s.tv_dir)
    s.config_dir = env.get("MM_CONFIG_DIR", s.config_dir)
    s.mode = env.get("MM_MODE", s.mode)
    if s.mode not in VALID_MODES:
        s.mode = "move"  # a typo in MM_MODE must not break every sort
    s.provider = env.get("MM_PROVIDER", s.provider)
    s.movie_provider = env.get("MM_MOVIE_PROVIDER", s.movie_provider)
    s.tv_provider = env.get("MM_TV_PROVIDER", s.tv_provider)
    s.tmdb_api_key = env.get("TMDB_API_KEY", s.tmdb_api_key)
    s.tvdb_api_key = env.get("TVDB_API_KEY", s.tvdb_api_key)
    s.tvdb_pin = env.get("TVDB_PIN", s.tvdb_pin)
    s.omdb_api_key = env.get("OMDB_API_KEY", s.omdb_api_key)
    s.trakt_client_id = env.get("TRAKT_CLIENT_ID", s.trakt_client_id)
    s.fanart_api_key = env.get("FANART_API_KEY", s.fanart_api_key)
    s.language = env.get("MM_LANGUAGE", s.language)
    if s.settings_file.exists():
        try:
            saved = json.loads(s.settings_file.read_text())
            saved.pop("provider", None)  # older versions saved the demo's MM_PROVIDER=fake here and it stuck
            if not saved.get("folders"):
                saved.pop("folders", None)  # not set up yet: built from the single-folder fields
            s.update(saved)
        except (ValueError, OSError):
            pass
    return s
