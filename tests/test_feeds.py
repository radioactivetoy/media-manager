"""Search feeds (Torznab/RSS, all mocked) and sending a release to the torrent client."""
import httpx
import pytest
from fastapi.testclient import TestClient

from mediamgr.feeds import FeedError, Feeds, matches, parse_items
from mediamgr.torrents import QBittorrent, Transmission
from mediamgr.web import create_app

TORZNAB = """<?xml version="1.0"?><rss xmlns:torznab="http://torznab.com/schemas/2015/feed"><channel>
<item><title>Some.Show.S02E03.1080p.WEB.x264-GRP</title><link>http://feed/dl/1.torrent</link><size>1500000000</size>
<torznab:attr name="seeders" value="40"/><torznab:attr name="infohash" value="AAAA"/></item>
<item><title>Some.Show.S02E03.720p.x264-OTHER</title><link>magnet:?xt=urn:btih:BBBB</link>
<torznab:attr name="seeders" value="5"/><torznab:attr name="size" value="700000000"/></item>
<item><title>Some.Show.S02.COMPLETE.1080p</title><link>http://feed/dl/pack.torrent</link><torznab:attr name="seeders" value="9"/></item>
<item><title>Some.Show.S02E04.1080p</title><link>http://feed/dl/4.torrent</link></item>
<item><title>Another.Show.S02E03.1080p</title><link>http://feed/dl/x.torrent</link></item>
</channel></rss>"""


def test_parse_and_match():
    items = parse_items(TORZNAB, "f")
    assert len(items) == 5 and items[0]["seeders"] == 40 and items[0]["hash"] == "aaaa"
    assert items[1]["size"] == 700000000
    assert matches("Some.Show.S02E03.1080p", "Some Show", 2, [3])
    assert not matches("Some.Show.S02E04.1080p", "Some Show", 2, [3])
    assert matches("Some.Show.S02.COMPLETE", "Some Show", 2, [3])  # a season pack covers it
    assert not matches("Another.Show.S02E03", "Some Show", 2, [3])
    assert matches("Some Show 2x03 720p", "Some Show", 2, [3])
    with pytest.raises(FeedError):
        parse_items("<error code='100' description='Incorrect API key'/>")
    with pytest.raises(FeedError):
        parse_items("<html>nope")


def test_search_filters_and_sorts():
    seen = []

    def handler(req):
        seen.append(dict(req.url.params))
        return httpx.Response(200, text=TORZNAB)
    f = Feeds([{"name": "mine", "url": "http://feed/api?x=1", "apikey": "K", "kind": "torznab"}],
              transport=httpx.MockTransport(handler))
    results, notes = f.search_episodes("Some Show", 2, [3])
    assert [r["seeders"] for r in results] == [40, 9, 5]
    assert seen[0]["t"] == "tvsearch" and seen[0]["apikey"] == "K" and seen[0]["x"] == "1" and seen[0]["ep"] == "3"
    assert notes == []


def test_bad_feed_is_a_note_not_a_crash():
    ok = Feeds([{"name": "a", "url": "http://a/api", "kind": "torznab"}, {"name": "b", "url": "http://b/api", "kind": "torznab"}],
               transport=httpx.MockTransport(lambda r: httpx.Response(200, text=TORZNAB) if r.url.host == "a"
                                             else httpx.Response(401)))
    results, notes = ok.search_episodes("Some Show", 2, None)
    assert results and "refused the API key" in notes[0]


def test_rss_feed_filtered_locally():
    f = Feeds([{"name": "r", "url": "http://r/rss", "kind": "rss"}],
              transport=httpx.MockTransport(lambda r: httpx.Response(200, text=TORZNAB)))
    results, _ = f.search_episodes("Some Show", 2, [4])
    assert [r["title"] for r in results][0].startswith("Some.Show.S02")


def test_fetch_torrent():
    f = Feeds([], transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"d8:announce3:abce")))
    assert f.fetch_torrent("magnet:?xt=urn:btih:X") == ("magnet", None)
    assert f.fetch_torrent("http://feed/a.torrent") == ("file", b"d8:announce3:abce")
    bad = Feeds([], transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"<html>")))
    with pytest.raises(FeedError):
        bad.fetch_torrent("http://feed/a.torrent")


def test_clients_add():
    calls = []

    def qb(req):
        calls.append((req.url.path, req.content))
        return httpx.Response(200, text="Ok.")
    q = QBittorrent("http://qb", "u", "p", httpx.MockTransport(qb))
    q.add("magnet:?xt=urn:btih:X", None, "mediamgr")
    q.add("", b"dxe", "mediamgr")
    assert b"urls=magnet" in calls[1][1] and b"tags=mediamgr" in calls[1][1]
    assert b"release.torrent" in calls[2][1] and b"mediamgr" in calls[2][1]

    rpc = []

    def tr(req):
        import json
        rpc.append(json.loads(req.content))
        return httpx.Response(200, json={"result": "success", "arguments": {}})
    t = Transmission("http://tr", "", "", httpx.MockTransport(tr))
    t.add("magnet:?xt=urn:btih:X", None, "mediamgr")
    assert rpc[0]["method"] == "torrent-add" and rpc[0]["arguments"] == {"labels": ["mediamgr"], "filename": "magnet:?xt=urn:btih:X"}


def test_api_settings_and_grab(service, monkeypatch):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    r = c.put("/api/config", json={"feeds": [{"name": "mine", "url": "http://feed/api", "apikey": "SECRET", "kind": "torznab"}]})
    assert r.status_code == 200
    got = c.get("/api/config").json()["feeds"]
    assert got == [{"name": "mine", "url": "http://feed/api", "apikey": "set", "kind": "torznab"}]
    # the UI echoes the mask back: the saved key must survive
    c.put("/api/config", json={"feeds": got})
    assert service.settings.feeds[0]["apikey"] == "SECRET"
    assert c.put("/api/config", json={"feeds": [{"url": "ftp://x"}]}).status_code == 400

    real = httpx.Client
    monkeypatch.setattr("mediamgr.feeds.httpx.Client", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(lambda req: httpx.Response(200, text=TORZNAB))}))
    res = c.post("/api/feeds/search", json={"show": "Some Show (2020)", "season": 2, "episodes": [3]}).json()
    assert [x["title"] for x in res["results"]][0] == "Some.Show.S02E03.1080p.WEB.x264-GRP"
    assert "link" not in res["results"][0]  # the browser never sees or sends a URL
    assert c.post("/api/feeds/grab", json={"id": 99}).status_code == 400
    assert c.post("/api/feeds/grab", json={"id": 1}).status_code == 400  # no torrent client set up yet
