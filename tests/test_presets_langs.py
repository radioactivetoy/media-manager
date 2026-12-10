"""Naming presets (built-in and your own) and languages in order of preference."""
import httpx
import pytest
from fastapi.testclient import TestClient

from mediamgr.matcher import make_job
from mediamgr.providers.fanart import _best
from mediamgr.providers.tmdb import TMDBProvider
from mediamgr.web import create_app


def _jobs(service, media, preset):
    res = service.scan_and_match(str(media / "source/manual"))
    movie = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    ep = next(i for i in res["items"] if i["match"] and i["match"]["kind"] == "tv")
    return {**make_job(movie, movie["match"]), "preset": preset}, {**make_job(ep, ep["match"]), "preset": preset}


def test_builtin_presets(service, media):
    lib = media / "destination"
    movie, ep = _jobs(service, media, "az_folders")
    plan = service.organizer.plan(movie)
    assert plan.target == str(lib / "Movies/S/Spirited Away (2001)/Spirited Away (2001).mkv")
    eplan = service.organizer.plan(ep)
    show_nfo = next(o.dst for o in eplan.ops if o.dst.endswith("tvshow.nfo"))
    assert "/TV Shows/" in show_nfo and show_nfo.split("/TV Shows/")[1].count("/") == 2  # Letter/Show (Year)/tvshow.nfo

    movie, _ = _jobs(service, media, "flat")
    plan = service.organizer.plan(movie)
    assert plan.target == str(lib / "Movies/Spirited Away (2001).mkv")
    images = [o.dst for o in plan.ops if o.kind == "image"]
    assert images and all("Spirited Away (2001)-" in x for x in images)  # no shared poster.jpg in the library root

    movie, _ = _jobs(service, media, "jellyfin_ids")
    assert "[imdbid-" in service.organizer.plan(movie).target or "[tmdbid-" in service.organizer.plan(movie).target


def test_custom_presets_and_preview(service, media):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    bad = c.put("/api/config", json={"custom_presets": [{"name": "Mine", "movie": "{titel}", "episode": "{show}/{show}"}]})
    assert bad.status_code == 400 and "{titel}" in bad.json()["detail"]
    ok = c.put("/api/config", json={"custom_presets": [{"name": "By year", "movie": "{year}/{title}", "episode": "{show}/S{season:02d}E{episode}"}]})
    assert ok.status_code == 200
    p = c.get("/api/presets").json()
    assert p["custom"][0]["id"] == "custom-by-year" and len(p["builtin"]) >= 7
    movie, _ = _jobs(service, media, "custom-by-year")
    assert service.organizer.plan(movie).target.endswith("Movies/2001/Spirited Away.mkv")
    pv = c.post("/api/naming/preview", json={"movie_template": "{title} ({year}) {plex_id}", "episode_template": "{show"}).json()
    assert pv["movie"]["path"] == "Movies/The Matrix (1999) {tmdb-603}.mkv" and not pv["episode"]["ok"]
    assert c.put("/api/config", json={"movie_template": "{nope}"}).status_code == 400


def test_language_fallback_tmdb():
    def handler(req):
        lang = req.url.params.get("language")
        if req.url.path.endswith("/tv/1/season/1/episode/2"):
            return httpx.Response(200, json={"name": "Episodio 2" if lang == "es-ES" else "Signals",
                                             "overview": "" if lang == "es-ES" else "English plot"})
        if req.url.path.endswith("/movie/9"):
            return httpx.Response(200, json={"id": 9, "title": "La película" if lang == "es-ES" else "The Movie",
                                             "overview": "Argumento" if lang == "es-ES" else "Plot"})
        return httpx.Response(404, json={})
    t = TMDBProvider("k", "es-ES, en-US")
    t._http = httpx.Client(transport=httpx.MockTransport(handler))
    e = t.episode("1", 1, 2)
    assert (e.title, e.overview) == ("Signals", "English plot")  # generic Spanish title replaced
    m = t.movie("9")
    assert (m.title, m.overview) == ("La película", "Argumento")  # first language kept when it has text


def test_fanart_language_order():
    items = [{"url": "en", "lang": "en", "likes": "9"}, {"url": "es", "lang": "es", "likes": "1"},
             {"url": "none", "lang": "00", "likes": "50"}, {"url": "de", "lang": "de", "likes": "99"}]
    assert _best(items, ["es", "en"]) == "es"
    assert _best(items, ["fr"]) == "none"


@pytest.mark.parametrize("raw,stored", [(" es-ES , en-US ", "es-ES,en-US"), ("", "en-US")])
def test_language_setting_is_cleaned(service, raw, stored):
    service.settings.update({"language": raw})
    assert service.settings.language == stored
