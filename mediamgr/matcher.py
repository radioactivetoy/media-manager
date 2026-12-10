"""Pick the most likely search result for a scanned file, and build the job the organizer needs."""
from __future__ import annotations

import difflib
import re
import unicodedata

from .providers import Match, Providers, ProviderError
from .scanner import MediaItem


AUTO_THRESHOLD = 0.8


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"^(the|a|an) ", "", s.strip())
    return s.strip()


def score(guess_title: str, guess_year: int | None, m: Match, rank: int = 99) -> float:
    """0..1. Title similarity, nudged by year; the site's own first hit counts as a fair guess (aliases, translations)."""
    t = difflib.SequenceMatcher(None, norm(guess_title), norm(m.title)).ratio()
    if rank == 0:
        t = max(t, 0.65)
    if guess_year and m.year:
        if guess_year == m.year:
            t += 0.1
        elif abs(guess_year - m.year) > 1:
            t -= 0.3
    return round(max(0.0, min(t, 1.0)), 3)


def _search_one(providers: Providers, kind: str, title: str, year: int | None, no_year: bool):
    results = providers.search(kind, title, year)
    if not results:
        return None, 0.0, []
    scores = {id(m): score(title, year, m, i) for i, m in enumerate(results)}
    ranked = sorted(results, key=lambda m: -scores[id(m)])
    top = ranked[0]
    conf = scores[id(top)]
    # Two equally good hits (e.g. a remake) with no year to separate them: lower confidence so the user decides.
    if len(ranked) > 1 and no_year and norm(ranked[1].title) == norm(top.title):
        conf = min(conf, 0.6)
    return top, conf, ranked


def best_match(item: MediaItem, providers: Providers) -> tuple[Match | None, float, list[Match]]:
    """Search the name the file gives; when that is not a sure match, also the other names it may go by (the full
    "Artist - Concert" name, the release or show folder's title) and keep the surest result."""
    g = item.guess
    kind = "movie" if g.kind == "movie" else "tv"
    best = _search_one(providers, kind, g.title, g.year, not g.year)
    for title, year in (getattr(g, "queries", None) or [])[:3]:
        if best[1] >= AUTO_THRESHOLD:
            break
        try:
            other = _search_one(providers, kind, title, year or g.year, not (year or g.year))
        except ProviderError:
            continue
        if other[1] > best[1]:
            seen = {(m.provider, m.id) for m in other[2]}
            best = (other[0], other[1], other[2] + [m for m in best[2] if (m.provider, m.id) not in seen])
    return best


def make_job(item: MediaItem | dict, match: Match | dict, overrides: dict | None = None) -> dict:
    item = item.to_dict() if isinstance(item, MediaItem) else item
    match = match.to_dict() if isinstance(match, Match) else match
    g = item["guess"]
    job = {
        "path": item["path"], "kind": match["kind"], "provider": match["provider"], "id": match["id"],
        "season": g.get("season"), "episodes": g.get("episodes") or [], "air_date": g.get("air_date"),
        "part": g.get("part"), "edition": g.get("edition"),
        "subtitles": item.get("subtitles", []), "extras": item.get("extras", []),
    }
    job.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return job



__all__ = ["best_match", "make_job", "score", "AUTO_THRESHOLD", "ProviderError"]
