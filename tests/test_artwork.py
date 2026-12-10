"""Choosing between the images found for a title."""
import httpx
from fastapi.testclient import TestClient

from mediamgr.providers.fanart import FanartTV
from mediamgr.providers.tmdb import TMDBProvider
from mediamgr.web import create_app


def test_pick_artwork_is_remembered_and_used(service, media):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    res = c.post("/api/scan", json={"path": str(media / "source/manual"), "recursive": False}).json()
    it = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    q = {"kind": "movie", "provider": "fake", "id": it["match"]["id"]}
    opts = c.get("/api/artwork", params=q).json()
    posters = opts["options"]["poster"]
    assert len(posters) > 1 and posters[0].get("auto") and opts["chosen"] == {}
    pick = posters[2]["url"]
    assert c.put("/api/artwork", json={**q, "type": "poster", "url": "https://evil.example/x.jpg"}).status_code == 502
    assert c.put("/api/artwork", json={**q, "type": "poster", "url": pick}).json()["chosen"] == {"poster": pick}
    job = {"path": it["path"], **q, "subtitles": [], "extras": []}
    d = c.post("/api/details", json=job).json()
    assert d["meta"]["poster_url"] == pick
    plan = c.post("/api/plan", json={"jobs": [job]}).json()[0]
    assert any(o.get("url") == pick for o in plan["ops"] if o["kind"] == "image") or pick in str(plan)
    assert c.put("/api/artwork", json={**q, "type": "poster", "url": None}).json()["chosen"] == {}
    assert c.post("/api/details", json=job).json()["meta"]["poster_url"] == posters[0]["url"]


def test_tmdb_and_fanart_option_lists():
    def handler(req):
        p = req.url.path
        if p.endswith("/movie/603/images"):
            assert "include_image_language" in req.url.params and "language" not in req.url.params
            return httpx.Response(200, json={"posters": [{"file_path": "/a.jpg", "iso_639_1": "en", "vote_average": 5},
                                                         {"file_path": "/b.jpg", "iso_639_1": None, "vote_average": 9}],
                                             "backdrops": [{"file_path": "/c.jpg"}], "logos": []})
        if p.endswith("/tv/81189"):
            return httpx.Response(200, json={
                "tvposter": [{"url": "https://assets.fanart.tv/fanart/tv/81189/tvposter/x.jpg", "lang": "en", "likes": "4"},
                             {"url": "https://assets.fanart.tv/fanart/tv/81189/tvposter/y.jpg", "lang": "de", "likes": "9"}],
                "seasonposter": [{"url": "https://assets.fanart.tv/fanart/tv/81189/seasonposter/s.jpg", "season": "2", "lang": "en"}]})
        return httpx.Response(404, json={})

    t = TMDBProvider("k"); t._http = httpx.Client(transport=httpx.MockTransport(handler))
    o = t.art_options("movie", "603")
    assert [i["url"].rsplit("/", 1)[1] for i in o["poster"]] == ["a.jpg", "b.jpg"]  # your language first
    assert o["poster"][0]["thumb"].startswith("https://image.tmdb.org/t/p/w342/") and "clearlogo" not in o
    f = FanartTV("k"); f._http = httpx.Client(transport=httpx.MockTransport(handler))
    a = f.all_art("tv", tvdb_id="81189")
    assert a["poster"][0]["url"].endswith("x.jpg") and "/preview/" in a["poster"][0]["thumb"]
    assert a["season2"][0]["url"].endswith("s.jpg")
