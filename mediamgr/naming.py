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
    segment = segment.replace("()", "").replace("[]", "").replace("{}", "")
    segment = re.sub(r"(\s+-\s*)+$", "", segment.strip())  # dangling " - " when a field was empty
    segment = re.sub(r"\s+-\s+-\s+", " - ", segment)
    return re.sub(r"\s+", " ", segment).strip()


def episode_code(episodes: list[int]) -> str:
    """[5] -> '05', [1, 2] -> '01-E02' (so the template's 'E{episode}' gives S01E01-E02)."""
    return "-E".join(f"{e:02d}" for e in episodes)


def render(template: str, **fields) -> str:
    safe = {k: (clean(v) if v else "") if isinstance(v, str) else (v if v is not None else "") for k, v in fields.items()}
    # A missing year must not crash ":02d"-style specs on other fields; only year is optional here.
    out = template.format(**safe)
    return "/".join(_tidy(s) for s in out.split("/") if _tidy(s))


def movie_path(template: str, title: str, year: int | None) -> str:
    return render(template, title=title, year=year or "")


def episode_path(template: str, show: str, year: int | None, season: int, episodes: list[int], episode_title: str) -> str:
    return render(template, show=show, year=year or "", season=season, episode=episode_code(episodes),
                  episode_title=episode_title or "")


# ------------------------------------------------------------------ presets
STD_MOVIE = "{title} ({year})/{title} ({year})"
STD_EPISODE = "{show} ({year})/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}"

PRESETS = {
    "standard": {"name": "Plex, Jellyfin, Emby, Kodi (standard)",
                 "description": "Title (Year)/Title (Year).mkv and Show (Year)/Season 01/Show - S01E01 - Episode.mkv",
                 "movie": STD_MOVIE, "episode": STD_EPISODE},
    "plex_ids": {"name": "Plex with IDs",
                 "description": "Adds {tmdb-603} / {tvdb-81189} to the folder so Plex never mismatches",
                 "movie": "{title} ({year}) {plex_id}/{title} ({year})",
                 "episode": "{show} ({year}) {plex_id}/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}"},
    "jellyfin_ids": {"name": "Jellyfin / Emby with IDs",
                     "description": "Adds [tmdbid-603] / [tvdbid-81189] to the folder so Jellyfin and Emby never mismatch",
                     "movie": "{title} ({year}) {jellyfin_id}/{title} ({year})",
                     "episode": "{show} ({year}) {jellyfin_id}/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}"},
    "quality": {"name": "Quality in the file name",
                "description": "Title (Year) - 2160p HEVC HDR10.mkv, read from the video itself",
                "movie": "{title} ({year})/{title} ({year}) - {quality}",
                "episode": "{show} ({year})/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title} - {quality}"},
    "year_folders": {"name": "Year folders for movies",
                     "description": "Movies/1999/The Matrix (1999)/The Matrix (1999).mkv; TV as standard",
                     "movie": "{year}/{title} ({year})/{title} ({year})", "episode": STD_EPISODE},
    "az_folders": {"name": "A to Z folders",
                   "description": "Movies/M/The Matrix (1999)/..., TV/S/Severance (2022)/... (ignores The, A, An)",
                   "movie": "{first}/{title} ({year})/{title} ({year})",
                   "episode": "{first}/{show} ({year})/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}"},
    "sagas": {"name": "Saga folders for movies",
              "description": "Movies/The Matrix Collection/The Matrix (1999)/...; movies in no saga stay at the top; TV as standard",
              "movie": "{collection}/{title} ({year})/{title} ({year})", "episode": STD_EPISODE},
    "flat": {"name": "Flat, no movie or season folders",
             "description": "Movies/The Matrix (1999).mkv and TV/Show/Show - S01E01 - Episode.mkv",
             "movie": "{title} ({year})", "episode": "{show}/{show} - S{season:02d}E{episode} - {episode_title}"},
}

FIELDS = {
    "movie": ["title", "year", "edition", "first", "collection", "tmdb", "imdb", "plex_id", "jellyfin_id",
              "quality", "resolution", "vcodec", "hdr", "acodec", "channels"],
    "episode": ["show", "year", "season", "episode", "episode_title", "first", "tmdb", "tvdb", "imdb", "plex_id",
                "jellyfin_id", "quality", "resolution", "vcodec", "hdr", "acodec", "channels"],
}
MEDIA_FIELDS = {"quality", "resolution", "vcodec", "hdr", "acodec", "channels"}
SAMPLE = {
    "movie": {"title": "The Matrix", "year": 1999, "edition": "", "collection": "The Matrix Collection", "tmdb": "603", "imdb": "tt0133093",
              "resolution": "1080p", "vcodec": "HEVC", "hdr": "", "acodec": "EAC3", "channels": "5.1"},
    "episode": {"show": "Severance", "year": 2022, "season": 1, "episode": "01", "episode_title": "Good News About Hell",
                "tmdb": "95396", "tvdb": "371980", "imdb": "tt11280740",
                "resolution": "2160p", "vcodec": "HEVC", "hdr": "Dolby Vision", "acodec": "EAC3 Atmos", "channels": "5.1"},
}


def first_letter(title: str) -> str:
    t = re.sub(r"^(the|a|an)\s+", "", (title or "").strip(), flags=re.I)
    c = unicodedata.normalize("NFKD", t[:1]).encode("ascii", "ignore").decode().upper()
    return c if c.isalpha() else "#"


def with_extras(kind: str, f: dict) -> dict:
    """Add the computed fields (first letter, Plex/Jellyfin id tags, quality) to the raw ones."""
    f = dict(f)
    for k in FIELDS[kind]:
        f.setdefault(k, "")
    f["first"] = first_letter(f.get("title") or f.get("show") or "")
    if kind == "movie":
        f["plex_id"] = f"{{tmdb-{f['tmdb']}}}" if f["tmdb"] else (f"{{imdb-{f['imdb']}}}" if f["imdb"] else "")
        f["jellyfin_id"] = f"[tmdbid-{f['tmdb']}]" if f["tmdb"] else (f"[imdbid-{f['imdb']}]" if f["imdb"] else "")
    else:
        f["plex_id"] = f"{{tvdb-{f['tvdb']}}}" if f["tvdb"] else (f"{{tmdb-{f['tmdb']}}}" if f["tmdb"] else "")
        f["jellyfin_id"] = f"[tvdbid-{f['tvdb']}]" if f["tvdb"] else (f"[tmdbid-{f['tmdb']}]" if f["tmdb"] else "")
    f["quality"] = " ".join(x for x in (f["resolution"], f["vcodec"], f["hdr"]) if x)
    return f


def check_template(kind: str, template: str) -> str:
    """Render the sample title with a template; raises ValueError in plain words when it is broken."""
    if not (template or "").strip():
        raise ValueError(f"The {'movie' if kind == 'movie' else 'episode'} naming is empty.")
    try:
        return render(template, **with_extras(kind, SAMPLE[kind]))
    except KeyError as e:
        raise ValueError(f"Unknown field {{{e.args[0]}}}. You can use: " + ", ".join("{" + x + "}" for x in FIELDS[kind])) from None
    except (ValueError, IndexError) as e:
        raise ValueError(f"The naming has a typo ({e}). Fields look like {{title}}; use {{{{ }}}} for a literal brace.") from None


def uses_media(template: str) -> bool:
    return any("{" + f in template for f in MEDIA_FIELDS)
