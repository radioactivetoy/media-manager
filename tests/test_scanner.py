from pathlib import Path

from mediamgr.matcher import norm
from mediamgr.scanner import scan


def _by_path(media):
    res = scan(media / "source")
    return {str(Path(i.path).relative_to(media)).replace("\\", "/"): i for i in res["items"]}, res


def test_only_real_videos_are_offered(media, expected):
    items, _ = _by_path(media)
    for f in expected:
        if f["role"] in ("sample", "extra", "incomplete", "junk", "archive", "subtitle", "nfo", "image"):
            assert f["path"] not in items, f"{f['role']} offered as a main video: {f['path']}"
    mains = {f["path"] for f in expected if f["role"] == "main"}
    assert mains <= set(items), mains - set(items)


def test_names_parse_to_expected_metadata(media, expected):
    items, _ = _by_path(media)
    misses = []
    for f in expected:
        e = f.get("expected") or {}
        if f["role"] != "main" or e.get("type") not in ("movie", "episode"):
            continue
        g = items[f["path"]].guess
        if e["type"] == "movie":
            titles = {norm(e["title"]), norm(e.get("original_title", ""))}
            ok = g.kind == "movie" and norm(g.title) in titles and (g.year in (None, e["year"]))
            ok = ok and g.part == e.get("part")
        elif e.get("air_date"):
            ok = g.kind == "episode" and g.air_date == e["air_date"]
        elif e.get("absolute_episode"):
            ok = g.kind == "episode" and g.episodes == [e["absolute_episode"]] and g.absolute
        else:
            ok = g.kind == "episode" and norm(g.title) == norm(e["show"]) and g.season == e["season"] and g.episodes == e["episodes"]
        if not ok:
            misses.append((f["path"], g))
    assert not misses, misses


def test_subtitles_and_extras_follow_their_video(media, expected):
    items, _ = _by_path(media)
    subs = [f for f in expected if f["role"] == "subtitle"]
    attached = {s for i in items.values() for s in i.subtitles}
    for f in subs:
        assert str(media / f["path"]) in attached, f["path"]
    inter = next(i for p, i in items.items() if "Interstellar" in p)
    assert sorted(e["type"] for e in inter.extras) == ["featurettes", "featurettes", "trailers"]


def test_rar_release_is_flagged(media):
    _, res = _by_path(media)
    assert any("Arrival" in a["folder"] for a in res["archives"])
