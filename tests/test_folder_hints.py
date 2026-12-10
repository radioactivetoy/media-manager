"""Folder names as extra evidence when a file's own name is weak or ambiguous."""
from pathlib import Path

from mediamgr.matcher import best_match
from mediamgr.providers import Match
from mediamgr.scanner import MediaItem, guess_from_path

ROOT = Path("/in")


def g(rel):
    return guess_from_path(ROOT / rel, ROOT)


def test_episode_only_names_take_the_show_and_season_folders():
    for rel, season, ep in [("Breaking Bad/Season 1/1x01.avi", 1, 1), ("Breaking Bad/Season 2/03.mkv", 2, 3),
                            ("Breaking Bad/S03/Episode 4.mkv", 3, 4)]:
        x = g(rel)
        assert (x.kind, x.title, x.season, x.episodes) == ("episode", "Breaking Bad", season, [ep]), rel


def test_generic_or_scrambled_file_names_take_the_release_folder():
    x = g("Arrival (2016)/movie.mkv")
    assert (x.title, x.year) == ("Arrival", 2016)
    x = g("Mad.Max.Fury.Road.2015.720p.BluRay.x264-SPARKS/sparks-madmax720.mkv")
    assert (x.title, x.year) == ("Mad Max Fury Road", 2015)


def test_a_good_file_name_keeps_its_title_and_borrows_the_year():
    x = g("Pink Floyd - Pulse 1995/Pink Floyd Pulse.mkv")
    assert (x.title, x.year) == ("Pink Floyd Pulse", 1995)
    x = g("Kids/Toy Story 3.mkv")  # a folder of your own says nothing about the film
    assert (x.title, x.year, x.queries) == ("Toy Story 3", None, [])


def test_dashed_names_search_the_whole_name_first():
    x = g("x/David Gilmour - Live at Pompeii (2017).mkv")
    assert (x.title, x.year) == ("David Gilmour - Live at Pompeii", 2017)
    assert ["David Gilmour", 2017] in x.queries


def test_release_folder_with_another_name_is_tried_too():
    x = g("Some.Concert.Film.2008.1080p.BluRay-GRP/David Gilmour - Remember That Night.mkv")
    assert ["Some Concert Film", 2008] in x.queries


class Sites:
    """A site that knows a concert film and an unrelated compilation with a similar name."""
    catalog = [Match("t", "1", "movie", "David Gilmour - Videos", 2008),
               Match("t", "2", "movie", "David Gilmour: Live at Pompeii", 2017),
               Match("t", "3", "movie", "Remember That Night", 2007)]

    def __init__(self):
        self.queries = []

    def search(self, kind, title, year=None):
        self.queries.append(title)
        words = set(title.lower().replace(":", " ").replace("-", " ").split())
        return [m for m in self.catalog if words & set(m.title.lower().replace(":", " ").replace("-", " ").split())]


def item(rel):
    return MediaItem(path=str(ROOT / rel), name=Path(rel).name, size=1, guess=g(rel))


def test_matcher_picks_the_whole_name():
    m, conf, _ = best_match(item("David Gilmou/David Gilmour - Live at Pompeii.mkv"), Sites())
    assert m.id == "2" and conf >= 0.8


def test_matcher_tries_the_folder_name_when_the_file_is_not_a_sure_match():
    sites = Sites()
    m, conf, ranked = best_match(item("Remember That Night (2007) 1080p/DG.Live.RAH.mkv"), sites)
    assert m.id == "3" and conf >= 0.8 and len(sites.queries) >= 1


def test_a_sure_match_does_not_search_again():
    sites = Sites()
    best_match(item("x/Remember That Night (2007).mkv"), sites)
    assert len(sites.queries) == 1
