"""Settings come from environment variables, overridable by /config/settings.json (edited from the UI)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

VALID_MODES = ("move", "copy", "hardlink")


def _split(value: str) -> list[str]:
    return [p.strip() for p in value.split(",") if p.strip()]


@dataclass
class Settings:
    source_dirs: list[str] = field(default_factory=lambda: ["/media/incoming"])
    movies_dir: str = "/media/movies"
    tv_dir: str = "/media/tv"
    config_dir: str = "/config"
    # move: rename in place / move across disks. hardlink: keeps the torrent seeding, falls back to copy across disks.
    mode: str = "move"
    provider: str = "auto"  # auto | tmdb | tvmaze | fake
    tmdb_api_key: str = ""
    language: str = "en-US"
    write_nfo: bool = True
    download_images: bool = True
    movie_template: str = "{title} ({year})/{title} ({year})"
    episode_template: str = "{show} ({year})/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}"
    min_video_mb: int = 0  # ignore videos smaller than this (0 = keep all; samples are skipped by name anyway)

    @property
    def settings_file(self) -> Path:
        return Path(self.config_dir) / "settings.json"

    def public(self) -> dict:
        data = asdict(self)
        data["tmdb_api_key"] = "set" if self.tmdb_api_key else ""
        return data

    def save(self) -> None:
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings_file.write_text(json.dumps(asdict(self), indent=2))

    def update(self, changes: dict) -> None:
        for key, value in changes.items():
            if key not in self.__dataclass_fields__ or key == "config_dir":
                continue
            if key == "tmdb_api_key" and value in ("set", None):
                continue  # UI echoes the masked value back
            if key == "mode" and value not in VALID_MODES:
                raise ValueError(f"mode must be one of {VALID_MODES}")
            if key == "source_dirs" and isinstance(value, str):
                value = _split(value)
            setattr(self, key, value)


def load_settings() -> Settings:
    env = os.environ
    s = Settings()
    if env.get("MM_SOURCE_DIRS"):
        s.source_dirs = _split(env["MM_SOURCE_DIRS"])
    s.movies_dir = env.get("MM_MOVIES_DIR", s.movies_dir)
    s.tv_dir = env.get("MM_TV_DIR", s.tv_dir)
    s.config_dir = env.get("MM_CONFIG_DIR", s.config_dir)
    s.mode = env.get("MM_MODE", s.mode)
    s.provider = env.get("MM_PROVIDER", s.provider)
    s.tmdb_api_key = env.get("TMDB_API_KEY", s.tmdb_api_key)
    s.language = env.get("MM_LANGUAGE", s.language)
    if s.settings_file.exists():
        try:
            s.update(json.loads(s.settings_file.read_text()))
        except (ValueError, OSError):
            pass
    return s
