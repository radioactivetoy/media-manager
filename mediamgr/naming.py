"""Turn metadata into library paths (Plex/Jellyfin/Kodi friendly by default)."""
from __future__ import annotations

import re
import unicodedata

BAD_CHARS = re.compile(r'[<>"/\\|?*\x00-\x1f]')


def clean(name: str) -> str:
    """Make a single path segment safe on Linux, SMB shares and Windows clients."""
    name = unicodedata.normalize("NFC", name or "")
    name = name.replace(":", " -").replace("/", "-")
    name = BAD_CHARS.sub("", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name.rstrip(". ") or "_"


def _tidy(segment: str) -> str:
    segment = segment.replace("()", "").replace("[]", "")
    segment = re.sub(r"(\s+-\s*)+$", "", segment.strip())  # dangling " - " when a field was empty
    segment = re.sub(r"\s+-\s+-\s+", " - ", segment)
    return re.sub(r"\s+", " ", segment).strip()


def episode_code(episodes: list[int]) -> str:
    """[5] -> '05', [1, 2] -> '01-E02' (so the template's 'E{episode}' gives S01E01-E02)."""
    return "-E".join(f"{e:02d}" for e in episodes)


def render(template: str, **fields) -> str:
    safe = {k: clean(v) if isinstance(v, str) else (v if v is not None else "") for k, v in fields.items()}
    # A missing year must not crash ":02d"-style specs on other fields; only year is optional here.
    out = template.format(**safe)
    return "/".join(_tidy(s) for s in out.split("/") if _tidy(s))


def movie_path(template: str, title: str, year: int | None) -> str:
    return render(template, title=title, year=year or "")


def episode_path(template: str, show: str, year: int | None, season: int, episodes: list[int], episode_title: str) -> str:
    return render(template, show=show, year=year or "", season=season, episode=episode_code(episodes),
                  episode_title=episode_title or "")
