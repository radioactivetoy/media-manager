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


def test_omdb_trakt_anilist_tvdb_fanart_mapping():
    from mediamgr.providers.anilist import AniListProvider
    from mediamgr.providers.fanart import FanartTV
    from mediamgr.providers.omdb import OMDbProvider
    from mediamgr.providers.trakt import TraktProvider
    from mediamgr.providers.tvdb import TVDBProvider

    def handler(req):
        u = str(req.url)
        if "omdbapi" in u:
            if "s=" in u:
                return httpx.Response(200, json={"Response": "True", "Search": [{"Title": "Dune", "Year": "2021", "imdbID": "tt1160419", "Poster": "N/A"}]})
            return httpx.Response(200, json={"Response": "True", "Title": "Dune", "Year": "2021", "Runtime": "155 min",
                                             "Genre": "Action, Sci-Fi", "imdbRating": "8.0", "Plot": "Spice."})
        if "trakt" in u:
            if "/search/" in u:
                return httpx.Response(200, json=[{"show": {"title": "Severance", "year": 2022, "ids": {"trakt": 154997}}}])
            return httpx.Response(200, json={"title": "Severance", "year": 2022, "ids": {"trakt": 154997, "tvdb": 371980},
                                             "genres": ["drama"], "status": "returning series"})
        if "anilist" in u:
            return httpx.Response(200, json={"data": {"Media": {"id": 154587, "title": {"english": "Frieren: Beyond Journey's End"},
                "startDate": {"year": 2023, "month": 9, "day": 29}, "episodes": 28, "coverImage": {"large": "c.jpg"},
                "streamingEpisodes": [{"title": "Episode 1 - The Journey's End", "thumbnail": "t.jpg"}]}}})
        if "thetvdb" in u:
            if u.endswith("/login"):
                return httpx.Response(200, json={"data": {"token": "tok"}})
            assert req.headers["authorization"] == "Bearer tok"
            if "/episodes/default" in u:
                return httpx.Response(200, json={"data": {"episodes": [{"name": "Good News About Hell", "aired": "2022-02-18", "seasonNumber": 1, "number": 1}]}})
            return httpx.Response(200, json={"data": {"id": 371980, "name": "Severance", "year": "2022", "image": "p.jpg",
                "artworks": [{"type": 3, "image": "bg.jpg", "score": 5}], "remoteIds": [{"id": "tt11280740", "sourceName": "IMDB"}],
                "seasons": [{"number": 1, "image": "s1.jpg", "type": {"type": "official"}}]}})
        if "fanart" in u:
            return httpx.Response(200, json={"hdtvlogo": [{"url": "logo.png", "lang": "en", "likes": "3"}],
                                             "seasonposter": [{"url": "sp2.jpg", "season": "2", "lang": "en", "likes": "1"}]})
        return httpx.Response(404, json={})

    def client():
        return httpx.Client(transport=httpx.MockTransport(handler))

    o = OMDbProvider("k"); o._http = client()
    assert o.search_movie("dune")[0].poster_url is None
    m = o.movie("tt1160419")
    assert (m.runtime, m.rating, m.genres) == (155, 8.0, ["Action", "Sci-Fi"])
    t = TraktProvider("cid"); t._http = client()
    assert t.search_tv("severance")[0].id == "154997"
    assert t.show("154997").tvdb_id == "371980"
    a = AniListProvider(); a._http = client()
    assert a.show("154587").year == 2023
    assert a.episode("154587", 1, 1).title == "The Journey's End"
    assert a.episode("154587", 1, 40).title == ""
    v = TVDBProvider("k"); v._http = client()
    s = v.show("371980")
    assert s.fanart_url == "bg.jpg" and s.imdb_id == "tt11280740" and s.season_posters == {1: "s1.jpg"}
    assert v.episode("371980", 1, 1).title == "Good News About Hell"
    f = FanartTV("k"); f._http = client()
    art = f.show_art("371980")
    assert art["clearlogo"] == "logo.png" and art["seasons"] == {2: "sp2.jpg"}
