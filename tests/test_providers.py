"""Check the TMDB and TVmaze response mapping with canned responses (no network)."""
import httpx

from mediamgr.providers.tmdb import TMDBProvider
from mediamgr.providers.tvmaze import TVmazeProvider


def mock(provider, routes):
    def handler(req):
        for key, body in routes.items():
            if req.url.path.endswith(key):
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    provider._http = httpx.Client(transport=httpx.MockTransport(handler))
    return provider


def test_tmdb_mapping():
    p = mock(TMDBProvider("k"), {
        "/search/movie": {"results": [{"id": 603, "title": "The Matrix", "release_date": "1999-03-30", "overview": "x", "poster_path": "/p.jpg"}]},
        "/movie/603": {"id": 603, "title": "The Matrix", "release_date": "1999-03-30", "genres": [{"name": "Action"}],
                       "imdb_id": "tt0133093", "poster_path": "/p.jpg", "backdrop_path": "/b.jpg", "runtime": 136},
        "/tv/1396/season/1/episode/1": {"name": "Pilot", "air_date": "2008-01-20", "still_path": "/s.jpg"},
        "/tv/1396": {"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20", "external_ids": {"tvdb_id": 81189},
                     "seasons": [{"season_number": 1, "poster_path": "/s1.jpg"}]},
    })
    m = p.search_movie("the matrix", 1999)[0]
    assert (m.title, m.year, m.id) == ("The Matrix", 1999, "603")
    meta = p.movie("603")
    assert meta.imdb_id == "tt0133093" and meta.fanart_url.endswith("/b.jpg")
    show = p.show("1396")
    assert show.tvdb_id == "81189" and show.season_posters[1].endswith("/s1.jpg")
    assert p.episode("1396", 1, 1).title == "Pilot"
    assert p.episode("1396", 9, 9).title == ""  # 404 -> empty episode, not a crash


def test_tvmaze_mapping():
    p = mock(TVmazeProvider(), {
        "/search/shows": [{"score": 1, "show": {"id": 169, "name": "Breaking Bad", "premiered": "2008-01-20", "summary": "<p>Chem</p>",
                                                  "image": {"medium": "m.jpg", "original": "o.jpg"}}}],
        "/shows/169/episodebynumber": {"name": "Pilot", "airdate": "2008-01-20", "summary": "<p>Walt</p>"},
        "/shows/169": {"id": 169, "name": "Breaking Bad", "premiered": "2008-01-20", "externals": {"imdb": "tt0903747", "thetvdb": 81189},
                       "image": {"original": "o.jpg"}, "_embedded": {"images": [{"type": "background", "main": True,
                       "resolutions": {"original": {"url": "bg.jpg"}}}], "seasons": [{"number": 1, "image": {"original": "s1.jpg"}}]}},
    })
    m = p.search_tv("breaking bad")[0]
    assert (m.title, m.year, m.overview) == ("Breaking Bad", 2008, "Chem")
    s = p.show("169")
    assert s.fanart_url == "bg.jpg" and s.season_posters == {1: "s1.jpg"} and s.imdb_id == "tt0903747"
    assert p.episode("169", 1, 1).overview == "Walt"
