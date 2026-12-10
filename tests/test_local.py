"""Data already in a folder: read it, show it for sorted titles, and overwrite it on request with undo."""
from fastapi.testclient import TestClient

from mediamgr.matcher import make_job
from mediamgr.providers.local import parse_nfo
from mediamgr.web import create_app


def _sort_spirited_away(service, media):
    res = service.scan_and_match(str(media / "source/manual"), recursive=False)
    it = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    out = service.execute([make_job(it, it["match"])], "copy")[0]
    assert out["status"] == "done"
    return media / "destination/Movies/Spirited Away (2001)"


def test_library_title_shows_local_data(service, media):
    folder = _sort_spirited_away(service, media)
    res = service.scan_and_match(str(folder))
    [it] = res["items"]
    assert it["in_library"] and it["match"]["provider"] == "local" and it["confidence"] == 1.0
    assert it["match"]["title"] == "Spirited Away" and it["match"]["year"] == 2001
    assert it["match"]["poster_url"].startswith("local://")
    meta = service.providers.movie("local", it["match"]["id"])
    assert meta.overview and meta.poster_url and meta.fanart_url

    # incoming files with an .nfo get it as an option but are still matched online
    src = media / "source/manual"
    (src / "Spirited Away.nfo").write_text("<movie><title>Spirited Away</title><year>2001</year></movie>")
    inc = next(i for i in service.scan_and_match(str(src), recursive=False)["items"] if i["name"] == "Spirited Away.mkv")
    assert inc["local"]["provider"] == "local" and inc["match"]["provider"] == "fake" and not inc["in_library"]

    # scene release notes are not mistaken for metadata
    (src / "Spirited Away.nfo").write_text("  ** SCENE GROUP PRESENTS **  \n  Spirited Away  ")
    assert parse_nfo(src / "Spirited Away.nfo") is None


def test_local_pictures_are_served_only_from_known_folders(service, media, tmp_path):
    folder = _sort_spirited_away(service, media)
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    poster = next(folder.glob("poster.*"))
    r = c.get("/api/poster", params={"provider": "local", "url": f"local://{poster}"})
    assert r.status_code == 200 and r.content == poster.read_bytes()
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"x")
    assert c.get("/api/poster", params={"provider": "local", "url": f"local://{outside}"}).status_code == 403
    assert c.get("/api/poster", params={"provider": "local", "url": f"local://{folder / 'Spirited Away (2001).nfo'}"}).status_code == 400


def test_refresh_overwrites_and_undo_restores(service, media):
    folder = _sort_spirited_away(service, media)
    nfo = folder / "Spirited Away (2001).nfo"
    poster = next(folder.glob("poster.*"))
    nfo.write_text("<movie><title>Spirited Away</title><plot>my own notes</plot></movie>")
    poster.write_bytes(b"\x89PNG old picture")
    res = service.scan_and_match(str(folder))
    [it] = res["items"]
    online = service.providers.search("movie", "Spirited Away")[0]
    job = {**make_job(it, online), "refresh": True}
    out = service.execute([job], "move")[0]
    assert out["status"] == "done", out
    assert (folder / "Spirited Away (2001).mkv").exists()  # the video stays where it is
    assert "my own notes" not in nfo.read_text() and poster.read_bytes() != b"\x89PNG old picture"
    assert any(o["action"] == "replaced" for o in out["ops"])
    service.organizer.undo(out["id"])
    assert "my own notes" in nfo.read_text() and poster.read_bytes() == b"\x89PNG old picture"
    assert (folder / "Spirited Away (2001).mkv").exists()


def test_sorting_from_local_data_copies_the_folders_own_nfo(service, media):
    src = media / "source/manual"
    own = b'<?xml version="1.0"?>\n<movie><title>Spirited Away</title><year>2001</year><plot>hand written</plot></movie>'
    (src / "Spirited Away.nfo").write_bytes(own)
    inc = next(i for i in service.scan_and_match(str(src), recursive=False)["items"] if i["name"] == "Spirited Away.mkv")
    out = service.execute([make_job(inc, inc["local"])], "copy")[0]
    assert out["status"] == "done", out
    assert (media / "destination/Movies/Spirited Away (2001)/Spirited Away (2001).nfo").read_bytes() == own
