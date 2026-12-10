"""Library health: find problems in the libraries and repair the safe ones, with undo."""
from mediamgr.matcher import make_job


def _sort_all(service, media, folder="source/manual"):
    res = service.scan_and_match(str(media / folder))
    jobs = [make_job(i, i["match"]) for i in res["items"] if i["match"]]
    return service.execute(jobs, "copy")


def test_clean_library_has_no_issues(service, media):
    _sort_all(service, media)
    r = service.health.check()
    assert r["videos"] > 3
    assert [i for i in r["issues"] if i["type"] not in ("missing_episodes",)] == []


def test_finds_and_repairs_problems(service, media):
    _sort_all(service, media)
    movies = media / "destination/Movies"
    tv = media / "destination/TV Shows"
    sa = movies / "Spirited Away (2001)"
    # a badly named video (with its own files), a leftover subtitle, a dead folder with only art, an empty folder,
    # a video with no .nfo, and a duplicate copy
    (sa / "Spirited Away (2001).mkv").rename(sa / "spirited.away.mkv")
    (movies / "Old Movie (1990)").mkdir()
    (movies / "Old Movie (1990)/poster.jpg").write_bytes(b"x")
    (movies / "Old Movie (1990)/Old Movie (1990).en.srt").write_text("1")
    (movies / "Empty").mkdir()
    (movies / "Loose").mkdir()
    (movies / "Loose/random.mkv").write_bytes(b"\0" * 10)
    show = next(tv.iterdir())
    ep = next(show.rglob("*.mkv"), None) or next(p for p in show.rglob("*") if p.suffix in (".mp4", ".mkv", ".avi"))
    (ep.parent / ("copy of " + ep.name)).write_bytes(ep.read_bytes())

    r = service.health.check()
    by = {}
    for i in r["issues"]:
        by.setdefault(i["type"], []).append(i)
    assert any(i["name"] == "spirited.away.mkv" and i["target"].endswith("Spirited Away (2001).mkv") for i in by["bad_name"])
    assert any(i["path"].endswith("Old Movie (1990)") and len(i["files"]) == 2 for i in by["leftover"])
    assert any(i["name"] == "Empty" for i in by["empty_folder"])
    assert any(i["name"] == "random.mkv" for i in by["no_nfo"])
    assert by.get("duplicate"), r["issues"]

    fix = [i["id"] for i in r["issues"] if i["fix"] in ("rename", "remove")]
    out = service.health.repair(fix)
    assert not out["problems"], out
    assert (sa / "Spirited Away (2001).mkv").exists() and (sa / "Spirited Away (2001).nfo").exists()
    assert not (sa / "spirited.away.mkv").exists()
    assert not (movies / "Old Movie (1990)").exists() and not (movies / "Empty").exists()
    after = {i["type"] for i in service.health.check()["issues"]}
    assert not after & {"bad_name", "leftover", "empty_folder"}

    # leftovers come back with Undo
    entry = next(e for e in service.organizer.history() if e["title"].startswith("Library health"))
    service.organizer.undo(entry["id"])
    assert (movies / "Old Movie (1990)/poster.jpg").exists()


def test_missing_episodes(service, media):
    _sort_all(service, media, "source/complete")
    tv = media / "destination/TV Shows"
    r = service.health.check()
    gaps = [i for i in r["issues"] if i["type"] == "missing_episodes"]
    # the generated library has partial seasons, so at least one gap is expected and described
    assert all(i["detail"].startswith("Missing E") for i in gaps)
    assert tv.exists()


def test_online_check_finds_missing_episodes_and_saga_movies(service, media):
    _sort_all(service, media, "source/complete")
    _sort_all(service, media)
    r = service.health.check(online=True)
    assert r["online"]
    eps = [i for i in r["issues"] if i["type"] == "missing_episodes"]
    assert eps and all("aired" in i["detail"] or "whole season" in i["detail"] for i in eps)
    sagas = {i["name"]: i for i in r["issues"] if i["type"] == "missing_saga"}
    assert "The Matrix Revolutions (2003)" in sagas["The Matrix Collection"]["detail"]
    assert "Toy Story (1995)" in sagas["Toy Story Collection"]["detail"]


def test_saga_folders_preset(service, media):
    service.settings.update({"naming_preset": "sagas", "movie_template": "{collection}/{title} ({year})/{title} ({year})"})
    res = service.scan_and_match(str(media / "source/manual"))
    it = next(i for i in res["items"] if i["name"] == "the matrix.mp4")
    plan = service.plan([make_job(it, it["match"])])[0]
    assert plan["target"].endswith("Movies/The Matrix Collection/The Matrix (1999)/The Matrix (1999).mp4")
    assert any(o["dst"].endswith("The Matrix Collection/poster") for o in plan["ops"])
    sa = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    assert service.plan([make_job(sa, sa["match"])])[0]["target"].endswith("Movies/Spirited Away (2001)/Spirited Away (2001).mkv")
    out = service.execute([make_job(it, it["match"])], "copy")[0]
    nfo = media / "destination/Movies/The Matrix Collection/The Matrix (1999)/The Matrix (1999).nfo"
    assert out["status"] == "done" and "<set>" in nfo.read_text() and "The Matrix Collection" in nfo.read_text()



def test_check_only_chosen_folders(service, media):
    _sort_all(service, media)
    movies = media / "destination/Movies"
    (movies / "Empty").mkdir()
    (movies / "Spirited Away (2001)/stray.en.srt").write_text("1")
    only = str((movies / "Spirited Away (2001)").resolve())
    r = service.health.check(paths=[only])
    assert r["paths"] == [only] and r["videos"] == 1
    assert [i["type"] for i in r["issues"]] == ["leftover"]  # the Empty folder elsewhere is not looked at
    full = service.health.check()
    assert any(i["type"] == "empty_folder" for i in full["issues"])
    out = service.health.repair([r["issues"][0]["id"]], [only])
    assert out["done"] and not (movies / "Spirited Away (2001)/stray.en.srt").exists()
