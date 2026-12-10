#!/usr/bin/env python3
"""Build an offline metadata catalog from gen_test_media.py's expected.json, for the 'fake' provider.

    python tools/catalog_from_expected.py test-media/expected.json test-media/catalog.json
    MM_PROVIDER=fake MM_FAKE_CATALOG=test-media/catalog.json mediamgr serve
"""
import json
import sys

# Years the generator does not record for shows; a real site would know them.
SHOW_YEARS = {"Breaking Bad": 2008, "The Office": 2005, "Severance": 2022, "Fawlty Towers": 1975, "Friends": 1994,
              "Lost": 2004, "Sherlock": 2010, "The Daily Show": 1996, "Frieren: Beyond Journey's End": 2023,
              "Scrubs": 2001, "The Simpsons": 1989, "Seinfeld": 1989, "Planet Earth II": 2016}


def main(src, dst):
    files = json.load(open(src, encoding="utf-8"))["files"]
    movies, shows = {}, {}
    for f in files:
        e = f.get("expected") or {}
        if f["role"] != "main":
            continue
        if e.get("type") == "movie":
            key = (e["title"], e["year"])
            m = movies.setdefault(key, {"id": f"m{len(movies) + 1}", "title": e["title"], "year": e["year"],
                                        "overview": f"Test entry for {e['title']}.", "aka": []})
            if e.get("original_title"):
                m["aka"].append(e["original_title"])
        elif e.get("type") == "episode":
            key = (e["show"], e.get("show_year"))
            s = shows.setdefault(key, {"id": f"s{len(shows) + 1}", "title": e["show"],
                                       "year": e.get("show_year") or SHOW_YEARS.get(e["show"], 2000),
                                       "overview": f"Test entry for {e['show']}.", "aka": [], "seasons": {},
                                       "episode_titles": {}, "dates": {}})
            if e.get("alt_show"):
                s["aka"] = sorted(set(s["aka"]) | {e["alt_show"]})
            season = e.get("season", 1)
            eps = e.get("episodes") or ([e["absolute_episode"]] if e.get("absolute_episode") else [1])
            s["seasons"][str(season)] = max(s["seasons"].get(str(season), 0), max(eps) + 10)
            if e.get("episode_title") and len(eps) == 1:
                s["episode_titles"][f"{season}x{eps[0]}"] = e["episode_title"]
            if e.get("air_date"):
                s["dates"][e["air_date"]] = [2026, 200]
                s["seasons"]["2026"] = 250
    json.dump({"movies": list(movies.values()), "shows": list(shows.values())}, open(dst, "w", encoding="utf-8"), indent=1)
    print(f"{len(movies)} movies, {len(shows)} shows -> {dst}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
