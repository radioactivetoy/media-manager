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
    assert sum(1 for p in posters if p.get("auto")) == 1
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


def test_trakt_match_gets_images_from_every_artwork_site(tmp_path):
    from mediamgr.config import Settings
    from mediamgr.providers import Providers

    def handler(req):
        p, u = req.url.path, str(req.url)
        if "trakt" in u and p.endswith("/shows/154997"):
            return httpx.Response(200, json={"title": "Severance", "year": 2022,
                                             "ids": {"trakt": 154997, "tvdb": 371980, "tmdb": 95396, "imdb": "tt11280740"}})
        if "themoviedb" in u and p.endswith("/tv/95396/images"):
            return httpx.Response(200, json={"posters": [{"file_path": "/t1.jpg", "iso_639_1": "en"}], "backdrops": [{"file_path": "/t2.jpg"}]})
        if "tvmaze" in u and p.endswith("/lookup/shows"):
            return httpx.Response(200, json={"id": 44933})
        if "tvmaze" in u and p.endswith("/shows/44933/images"):
            return httpx.Response(200, json=[{"type": "poster", "resolutions": {"original": {"url": "https://static.tvmaze.com/m.jpg"}}}])
        if "fanart" in u and p.endswith("/tv/371980"):
            return httpx.Response(200, json={"tvposter": [{"url": "https://assets.fanart.tv/fanart/tv/371980/tvposter/f.jpg", "lang": "en", "likes": "3"}],
                                             "hdtvlogo": [{"url": "https://assets.fanart.tv/fanart/tv/371980/hdtvlogo/l.png", "lang": "en"}]})
        return httpx.Response(404, json={})

    s = Settings(config_dir=str(tmp_path), trakt_client_id="cid", tmdb_api_key="k", fanart_api_key="f")
    pv = Providers(s)
    for name in ("trakt", "tmdb", "tvmaze"):
        pv.get(name)._http = httpx.Client(transport=httpx.MockTransport(handler))
    pv.fanart._http = httpx.Client(transport=httpx.MockTransport(handler))
    res = pv.art_options("tv", "trakt", "154997")
    srcs = {x["id"]: x for x in res["sources"]}
    assert srcs["tmdb"]["count"] == 2 and srcs["tvmaze"]["count"] == 1 and srcs["fanart"]["count"] == 2
    assert srcs["tvdb"]["note"] == "no key in Settings" and srcs["trakt"]["note"] == "has no image lists"
    assert {o["source"] for o in res["options"]["poster"]} >= {"TMDB", "TVmaze", "Fanart.tv"}
    logo = res["options"]["clearlogo"][0]
    assert logo["auto"] and logo["source"] == "Fanart.tv"  # Fanart.tv filled it in automatically


def test_list_poster_uses_small_versions(service, media):
    from mediamgr.organizer import thumb_url
    assert thumb_url("https://image.tmdb.org/t/p/original/a.jpg") == "https://image.tmdb.org/t/p/w342/a.jpg"
    assert thumb_url("https://assets.fanart.tv/fanart/tv/1/tvposter/x.jpg") == "https://assets.fanart.tv/preview/tv/1/tvposter/x.jpg"
    res = service.scan_and_match(str(media / "source/manual"), recursive=False)
    it = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    from mediamgr.matcher import make_job
    assert service.plan([make_job(it, it["match"])])[0]["poster"].startswith("fake://")
