from fastapi.testclient import TestClient

from mediamgr.providers import ProviderError
from mediamgr.web import create_app


def test_api_flow(service, media):
    c = TestClient(create_app(service))
    assert c.get("/api/browse").status_code == 401
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"
    assert c.get("/api/auth/status").json()["setup"] is True
    assert c.post("/api/auth/setup", json={"user": "nestor", "password": "short"}).status_code == 400
    assert c.post("/api/auth/setup", json={"user": "nestor", "password": "long enough pw"}).status_code == 200
    assert c.post("/api/auth/setup", json={"user": "x", "password": "another one!"}).status_code == 409
    c.post("/api/auth/logout"); c.cookies.clear()
    assert c.post("/api/auth/login", json={"user": "nestor", "password": "wrong password"}).status_code == 401
    assert c.post("/api/auth/login", json={"user": "nestor", "password": "long enough pw"}).status_code == 200
    roots = c.get("/api/browse").json()["dirs"]
    assert len(roots) == 3
    assert c.get("/api/browse", params={"path": "/etc"}).status_code == 403
    res = c.post("/api/scan", json={"path": str(media / "source/manual")}).json()
    item = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    hits = c.post("/api/search", json={"kind": "movie", "query": "spirited away"}).json()
    assert hits[0]["title"] == "Spirited Away"
    job = {"path": item["path"], "kind": "movie", "provider": "fake", "id": hits[0]["id"], "subtitles": [], "extras": []}
    plan = c.post("/api/plan", json={"jobs": [job]}).json()[0]
    assert plan["ok"] and plan["target"].endswith("Spirited Away (2001)/Spirited Away (2001).mkv")
    out = c.post("/api/execute", json={"jobs": [job], "mode": "copy"}).json()[0]
    assert out["status"] == "done"
    hist = c.get("/api/history").json()
    assert hist[0]["title"] == "Spirited Away (2001)"
    assert c.post(f"/api/undo/{hist[0]['id']}").json()["status"] == "undone"


def test_details_and_poster(service, media):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    res = c.post("/api/scan", json={"path": str(media / "source/complete"), "recursive": False}).json()
    names = {i["name"] for i in res["items"]}
    assert "Breaking.Bad.S01E01.720p.BluRay.x264-DEMAND.mkv" in names
    assert not any("Severance.S01E01" in n for n in names)  # inside a release folder: needs recursive
    it = next(i for i in res["items"] if i["name"].startswith("Breaking.Bad"))
    job = {"path": it["path"], "kind": "tv", "provider": "fake", "id": it["match"]["id"], "season": 1, "episodes": [1],
           "subtitles": [], "extras": []}
    d = c.post("/api/details", json=job).json()
    assert d["meta"]["title"] == "Breaking Bad" and d["episodes"][0]["episode"] == 1
    assert any(n["path"].endswith("tvshow.nfo") for n in d["nfo"])
    r = c.get("/api/poster", params={"provider": "fake", "title": "Breaking Bad"})
    assert r.headers["content-type"].startswith("image/svg")
    assert c.get("/api/poster", params={"provider": "tmdb", "url": "http://169.254.169.254/x"}).status_code == 400
    sites = c.get("/api/sites").json()
    assert {s["id"] for s in sites["sites"]} >= {"tmdb", "tvdb", "tvmaze", "trakt", "omdb", "anilist"}


def test_artwork_explained_and_demo_fallback(service, media, monkeypatch):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    service.settings.fanart_api_key = "abc"
    res = c.post("/api/scan", json={"path": str(media / "source/manual"), "recursive": False}).json()
    it = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    job = {"path": it["path"], "kind": "movie", "provider": "fake", "id": it["match"]["id"], "subtitles": [], "extras": []}
    d = c.post("/api/details", json=job).json()
    assert "offline demo catalog" in d["art_note"]
    # Unreachable artwork gives a placeholder, not an error.
    monkeypatch.setattr(service.providers.get("tvmaze"), "image", lambda url: (_ for _ in ()).throw(ProviderError("down")))
    r = c.get("/api/poster", params={"provider": "tvmaze", "url": "https://static.tvmaze.com/x.jpg", "title": "X"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg")
    # Demo mode: with no keys, movies fall back to the offline catalog and TV uses TVmaze.
    service.settings.provider = "auto"
    assert service.providers.choice("movie") == "fake"
    assert service.providers.choice("tv") == "tvmaze"


def test_saved_settings_never_pin_global_provider(tmp_path, monkeypatch):
    import json
    from mediamgr.config import load_settings
    monkeypatch.setenv("MM_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("MM_PROVIDER", raising=False)
    (tmp_path / "settings.json").write_text(json.dumps({"provider": "fake", "fanart_api_key": "abc"}))
    s = load_settings()
    assert s.provider == "auto" and s.fanart_api_key == "abc"
    s.save()
    assert "provider" not in json.loads((tmp_path / "settings.json").read_text())
