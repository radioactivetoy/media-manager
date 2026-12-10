"""Watch folders and torrents with a tag: sorted without you when the match is sure enough."""
import json
import time
from urllib.parse import parse_qs

import httpx

from mediamgr.auto import map_path


def _watch_manual(service, media, **extra):
    service.settings.update({"folders": [
        {"name": "Manual", "path": str(media / "source/manual"), "kind": "unsorted", "watch": True},
        {"name": "Complete", "path": str(media / "source/complete"), "kind": "unsorted"},
        {"name": "Movies", "path": str(media / "destination/Movies"), "kind": "movies"},
        {"name": "TV", "path": str(media / "destination/TV Shows"), "kind": "tv"},
    ], **extra})


def test_watch_folder_sorts_sure_matches_only(service, media):
    _watch_manual(service, media, auto_mode="hardlink")
    assert service.auto.enabled()
    later = time.time() + 3600  # every file has settled
    [run] = service.auto.run_once(now=later)
    assert run["source"] == "Manual" and run["kind"] == "watch"
    assert any(s["title"].startswith("Spirited Away") for s in run["sorted"])
    assert (media / "destination/Movies/Spirited Away (2001)/Spirited Away (2001).mkv").exists()
    assert any(w["name"] == "holiday video 2023.mp4" for w in run["waiting"])
    assert (media / "source/manual/Spirited Away.mkv").exists()  # hardlink keeps the original
    # the next run does not sort the hardlinked originals again
    assert service.auto.run_once(now=later)[0]["sorted"] == []
    assert any(w["name"] == "holiday video 2023.mp4" for w in service.auto.waiting())
    assert service.auto.log()[0]["source"] == "Manual"
    # folders without Watch are left alone
    assert not (media / "destination/TV Shows/Breaking Bad (2008)").exists()


def test_fresh_files_wait_until_settled(service, media):
    _watch_manual(service, media)
    [run] = service.auto.run_once(now=time.time()) or [{"sorted": []}]
    assert run["sorted"] == []


def test_several_libraries_need_an_auto_target(service, media):
    kids = media / "destination/Kids"
    kids.mkdir()
    _watch_manual(service, media)
    folders = service.settings.folder_list() + [{"name": "Kids", "path": str(kids), "kind": "movies"}]
    service.settings.update({"folders": folders})
    [run] = service.auto.run_once(now=time.time() + 3600)
    assert not any(s["target"].endswith(".mkv") and "Movies" in s["target"] for s in run["sorted"])
    assert any("choose one" in w["why"] for w in run["waiting"])
    service.settings.update({"auto_movies_to": "kids"})
    [run] = service.auto.run_once(now=time.time() + 3600)
    assert any(s["target"].startswith(str(kids)) for s in run["sorted"])


def test_map_path():
    assert map_path("/downloads/x/y.mkv", "/downloads=/media/incoming") == "/media/incoming/x/y.mkv"
    assert map_path("/downloadsX/y", "/downloads=/m") == "/downloadsX/y"
    assert map_path("/a/b", "/x=/y\n/a=/c") == "/c/b"


def _qbit(media, calls):
    def handler(req: httpx.Request):
        calls.append((req.url.path, req.content.decode()))
        if req.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.")
        if req.url.path == "/api/v2/torrents/info":
            return httpx.Response(200, json=[
                {"hash": "aaa", "name": "Spirited Away.mkv", "progress": 1, "tags": "mediamgr, other",
                 "content_path": "/downloads/manual/Spirited Away.mkv"},
                {"hash": "bbb", "name": "untagged", "progress": 1, "tags": "", "content_path": "/downloads/x"},
                {"hash": "ccc", "name": "holiday video 2023.mp4", "progress": 1, "tags": "mediamgr",
                 "content_path": "/downloads/manual/holiday video 2023.mp4"},
            ])
        return httpx.Response(200, text="")
    return httpx.MockTransport(handler)


def test_qbittorrent_tagged_torrents_are_sorted_and_retagged(service, media):
    service.settings.update({"torrent_client": "qbittorrent", "torrent_url": "http://qbit:8080",
                             "torrent_path_map": f"/downloads={media / 'source'}"})
    calls = []
    service.auto.transport = _qbit(media, calls)
    runs = service.auto.run_once()
    by = {r["source"]: r for r in runs}
    assert set(by) == {"Spirited Away.mkv", "holiday video 2023.mp4"}  # untagged one ignored
    assert by["Spirited Away.mkv"]["sorted"] and by["Spirited Away.mkv"]["tagged"] == "mediamgr-sorted"
    assert by["holiday video 2023.mp4"]["tagged"] == "mediamgr-check"
    assert (media / "source/manual/Spirited Away.mkv").exists()  # hardlink by default: still seeding
    tags = [parse_qs(body) for path, body in calls if path.endswith("Tags")]
    assert {"hashes": ["aaa"], "tags": ["mediamgr"]} in tags and {"hashes": ["aaa"], "tags": ["mediamgr-sorted"]} in tags


def test_transmission_labels(service, media):
    service.settings.update({"torrent_client": "transmission", "torrent_url": "http://tr:9091",
                             "torrent_path_map": f"/data={media / 'source'}"})
    sent = []

    def handler(req: httpx.Request):
        if req.headers.get("X-Transmission-Session-Id") != "s1":
            return httpx.Response(409, headers={"X-Transmission-Session-Id": "s1"})
        body = json.loads(req.content)
        sent.append(body)
        if body["method"] == "torrent-get":
            return httpx.Response(200, json={"result": "success", "arguments": {"torrents": [
                {"id": 7, "name": "Spirited Away.mkv", "downloadDir": "/data/manual", "percentDone": 1,
                 "labels": ["mediamgr", "kids"]},
                {"id": 8, "name": "half", "downloadDir": "/data/manual", "percentDone": 0.5, "labels": ["mediamgr"]},
            ]}})
        return httpx.Response(200, json={"result": "success", "arguments": {}})
    service.auto.transport = httpx.MockTransport(handler)
    [run] = service.auto.run_once()
    assert run["sorted"] and run["tagged"] == "mediamgr-sorted"
    s = next(b for b in sent if b["method"] == "torrent-set")
    assert s["arguments"] == {"ids": [7], "labels": ["kids", "mediamgr-sorted"]}


def test_torrent_outside_folders_is_reported(service, media):
    service.settings.update({"torrent_client": "qbittorrent", "torrent_url": "http://qbit:8080"})
    service.auto.transport = _qbit(media, [])
    runs = service.auto.run_once()
    assert all("not inside any of your folders" in r["errors"][0] for r in runs)
