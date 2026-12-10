import os
import time

from fastapi.testclient import TestClient

from mediamgr.cache import Cache
from mediamgr.web import create_app


def _manual(service, media, **kw):
    return service.scan_and_match(str(media / "source/manual"), **kw)


def test_second_scan_comes_from_cache(service, media, monkeypatch):
    first = _manual(service, media)
    assert not any(i.get("cached") for i in first["items"])
    calls = []
    monkeypatch.setattr(service.providers, "search", lambda *a, **k: calls.append(a) or [])
    second = _manual(service, media)
    matched = [i for i in second["items"] if i["match"]]
    assert matched and all(i.get("cached") for i in matched)
    assert not calls  # no site asked
    assert service.cache.scanned(str((media / "source/manual").resolve()))


def test_user_pick_survives_look_up_again(service, media):
    res = _manual(service, media)
    it = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    pick = {**it["match"], "title": "My Own Pick"}
    service.remember([{"path": it["path"], "match": pick, "overrides": {"year": 1999}, "selected": True}])
    again = _manual(service, media, refresh=True)
    it2 = next(i for i in again["items"] if i["name"] == "Spirited Away.mkv")
    assert it2["match"]["title"] == "My Own Pick" and it2["overrides"] == {"year": 1999} and it2["selected"] is True


def test_changed_file_misses_cache(service, media):
    res = _manual(service, media)
    it = next(i for i in res["items"] if i["match"])
    assert service.cache.get_file(it["path"])
    with open(it["path"], "ab") as f:
        f.write(b"more")
    assert service.cache.get_file(it["path"]) is None


def test_sorted_file_is_forgotten(service, media):
    res = _manual(service, media)
    it = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    job = {"path": it["path"], "kind": "movie", "provider": "fake", "id": it["match"]["id"], "subtitles": [], "extras": []}
    assert service.execute([job], "copy")[0]["status"] == "done"
    assert service.cache.get_file(it["path"]) is None


def test_expiry_and_missing_files(tmp_path):
    f = tmp_path / "a.mkv"
    f.write_bytes(b"x")
    g = tmp_path / "b.mkv"
    g.write_bytes(b"y")
    c = Cache(str(tmp_path / "cfg"))
    c.put_file(str(f), {"match": {"id": 1}})
    c.put_file(str(g), {"match": {"id": 2}})
    c.put("search", "k", [1])
    c._run("UPDATE files SET updated=? WHERE path=?", (time.time() - 40 * 86400, str(f)))
    c._run("UPDATE kv SET updated=?", (time.time() - 40 * 86400,))
    assert c.prune(0)["expired"] == 0  # 0 = keep forever
    out = c.prune(30)
    assert out["expired"] == 2 and c.get_file(str(f)) is None and c.get("search", "k") is None
    os.remove(g)
    assert c.prune(30)["missing"] == 1 and c.stats()["files"] == 0


def test_state_and_cache_api(service, media):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    folder = str(media / "source/manual")
    assert c.get("/api/browse", params={"path": folder}).json()["scanned"] is None
    res = c.post("/api/scan", json={"path": folder}).json()
    assert c.get("/api/browse", params={"path": folder}).json()["scanned"]["recursive"] is True
    it = res["items"][0]
    assert c.post("/api/state", json={"items": [{"path": it["path"], "selected": False}]}).json()["saved"] == 1
    again = c.post("/api/scan", json={"path": folder}).json()
    assert next(i for i in again["items"] if i["path"] == it["path"])["selected"] is False
    assert c.get("/api/cache").json()["files"] >= 1
    assert c.delete("/api/cache").status_code == 200
    assert c.get("/api/cache").json()["files"] == 0
    assert c.put("/api/config", json={"cache_days": "x"}).status_code == 400
    assert c.put("/api/config", json={"cache_days": 7}).status_code == 200
    assert c.get("/api/config").json()["cache_days"] == 7


def test_subfolders_of_a_scanned_folder_count_as_scanned(service, media):
    root = (media / "source").resolve()
    service.scan_and_match(str(root))
    sub = service.cache.scanned(str(root / "complete"))
    assert sub and sub["via"] == str(root)
    res = service.scan_and_match(str(root / "complete"))
    matched = [i for i in res["items"] if i["match"]]
    assert matched and all(i.get("cached") for i in matched)  # straight from the parent's scan
    service.scan_and_match(str(root / "manual"), recursive=False)
    assert service.cache.scanned(str(root / "manual"))["recursive"] is False


def test_ignored_files_and_folders_are_left_out(service, media):
    from fastapi.testclient import TestClient
    from mediamgr.web import create_app
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    root = (media / "source/manual").resolve()
    names = {i["name"] for i in c.post("/api/scan", json={"path": str(root)}).json()["items"]}
    assert "Spirited Away.mkv" in names
    sub = next(d for d in root.iterdir() if d.is_dir())
    assert c.post("/api/ignore", json={"paths": [str(root / "Spirited Away.mkv"), str(sub)]}).json()["ignored"] == 2
    assert c.post("/api/ignore", json={"paths": ["/etc"]}).status_code == 403
    res = c.post("/api/scan", json={"path": str(root)}).json()
    left = {i["name"] for i in res["items"]}
    assert "Spirited Away.mkv" not in left and not any(i["path"].startswith(str(sub)) for i in res["items"])
    assert {e["name"] for e in res["ignored"]} == {"Spirited Away.mkv", sub.name}
    browse = c.get("/api/browse", params={"path": str(root)}).json()
    assert sub.name not in {d["name"] for d in browse["dirs"]} and "Spirited Away.mkv" not in {v["name"] for v in browse["videos"]}
    assert c.post("/api/unignore", json={"paths": [str(sub)]}).json()["returned"] == 1
    again = c.post("/api/scan", json={"path": str(root)}).json()
    assert any(i["path"].startswith(str(sub)) for i in again["items"]) and len(again["ignored"]) == 1


def test_rematch_forgets_the_pick_for_those_files_only(service, media):
    root = media / "source/manual"
    res = service.scan_and_match(str(root))
    sa = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    other = next(i for i in res["items"] if i["match"] and i["name"] != "Spirited Away.mkv")
    for it in (sa, other):
        service.remember([{"path": it["path"], "match": {**it["match"], "title": "Picked"}}])
    [fresh] = service.rematch([sa["path"]])
    assert fresh["match"]["title"] == "Spirited Away" and not fresh.get("cached")
    again = {i["path"]: i for i in service.scan_and_match(str(root))["items"]}
    assert again[sa["path"]]["match"]["title"] == "Spirited Away" and again[other["path"]]["match"]["title"] == "Picked"
