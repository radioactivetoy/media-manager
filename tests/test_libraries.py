"""Several named folders (Unsorted, Movies, TV shows), choosing the library, and moving titles between libraries."""
import pytest
from fastapi.testclient import TestClient

from mediamgr.config import Settings
from mediamgr.matcher import make_job
from mediamgr.web import create_app


def _two_movie_libraries(service, media):
    kids = media / "destination/Kids movies"
    kids.mkdir()
    service.settings.update({"folders": [
        {"name": "Downloads", "path": str(media / "source"), "kind": "unsorted"},
        {"name": "Movies", "path": str(media / "destination/Movies"), "kind": "movies"},
        {"name": "Kids movies", "path": str(kids), "kind": "movies"},
        {"name": "TV", "path": str(media / "destination/TV Shows"), "kind": "tv"},
    ]})
    return kids


def _spirited(service, media):
    res = service.scan_and_match(str(media / "source/manual"), recursive=False)
    return next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")


def test_folders_built_from_old_settings_and_validated(tmp_path):
    s = Settings(source_dirs=["/a", "/b"], movies_dir="/m", tv_dir="/t", config_dir=str(tmp_path))
    assert [(f["name"], f["kind"]) for f in s.folder_list()] == [
        ("Incoming: a", "unsorted"), ("Incoming: b", "unsorted"), ("Movies", "movies"), ("TV shows", "tv")]
    with pytest.raises(ValueError):
        s.update({"folders": [{"name": "X", "path": "/x", "kind": "music"}]})
    with pytest.raises(ValueError):
        s.update({"folders": [{"name": "X", "path": "/x"}, {"name": "x", "path": "/y"}]})
    with pytest.raises(ValueError):
        s.update({"folders": [{"path": "/x"}, {"path": "/x/"}]})
    s.update({"folders": [{"path": "/films/", "kind": "movies"}, {"name": "Series", "path": "/series", "kind": "tv"}]})
    assert s.folder_list()[0] == {"name": "films", "path": "/films", "kind": "movies", "watch": False}
    assert s.movies_dir == "/films" and s.tv_dir == "/series" and s.source_dirs == []
    assert s.find_folder("SERIES", "tv") == "/series" and s.find_folder("Series", "movies") == "Series"


def test_one_library_is_automatic_several_need_a_choice(service, media):
    it = _spirited(service, media)
    job = make_job(it, it["match"])
    assert service.plan([job])[0]["target"].startswith(str(media / "destination/Movies"))
    kids = _two_movie_libraries(service, media)
    p = service.plan([job])[0]
    assert not p["ok"] and "choose one" in p["error"]
    p = service.plan([{**job, "library": str(kids)}])[0]
    assert p["ok"] and p["target"] == str(kids / "Spirited Away (2001)/Spirited Away (2001).mkv")
    assert not service.plan([{**job, "library": "/elsewhere"}])[0]["ok"]
    out = service.execute([{**job, "library": str(kids)}], "copy")[0]
    assert out["status"] == "done" and any((kids / "Spirited Away (2001)").glob("poster.*"))


def test_resort_in_place_or_move_to_another_library(service, media):
    kids = _two_movie_libraries(service, media)
    it = _spirited(service, media)
    job = {**make_job(it, it["match"]), "library": str(media / "destination/Movies")}
    assert service.execute([job], "copy")[0]["status"] == "done"
    old = media / "destination/Movies/Spirited Away (2001)"
    (old / "Spirited Away (2001).en.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhi\n")

    # same library, no choice: stays put, metadata rewritten
    [lib_it] = service.scan_and_match(str(old))["items"]
    assert lib_it["in_library"]
    online = service.providers.search("movie", "Spirited Away")[0]
    same = {**make_job(lib_it, online), "refresh": True}
    out = service.execute([same], "copy")[0]
    assert out["status"] == "done" and (old / "Spirited Away (2001).mkv").exists()

    # another library: the video moves (even in copy mode) with its own files; the old folder goes
    moved = service.execute([{**same, "library": str(kids)}], "copy")[0]
    assert moved["status"] == "done", moved
    new = kids / "Spirited Away (2001)"
    assert (new / "Spirited Away (2001).mkv").exists() and (new / "Spirited Away (2001).en.srt").exists()
    assert (new / "Spirited Away (2001).nfo").exists() and any(new.glob("poster.*"))
    assert not old.exists()

    # undo puts everything back
    service.organizer.undo(moved["id"])
    assert (old / "Spirited Away (2001).mkv").exists() and (old / "Spirited Away (2001).en.srt").exists()
    assert any(old.glob("poster.*")) and (old / "Spirited Away (2001).nfo").exists()
    assert not (new / "Spirited Away (2001).mkv").exists()


def test_tree_shows_named_folders(service, media):
    _two_movie_libraries(service, media)
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    roots = c.get("/api/browse").json()["dirs"]
    assert [(r["name"], r["kind"]) for r in roots] == [
        ("Downloads", "unsorted"), ("Movies", "movies"), ("Kids movies", "movies"), ("TV", "tv")]
    sub = c.get("/api/browse", params={"path": str(media / "source/manual")}).json()
    assert sub["crumbs"][0]["name"] == "Downloads"
    cfg = c.get("/api/config").json()
    assert len(cfg["folders"]) == 4
    assert c.put("/api/config", json={"folders": [{"name": "A", "path": "/a", "kind": "nope"}]}).status_code == 400
