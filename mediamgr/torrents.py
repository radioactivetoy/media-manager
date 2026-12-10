"""Talk to the torrent client: list finished torrents that carry your tag, then swap the tag when done.

qBittorrent uses tags (Web UI API v2). Transmission (3.0 or newer) uses labels over its RPC.
"""
from __future__ import annotations

import httpx


class TorrentError(Exception):
    pass


def _tags(value) -> list[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return [x.strip() for x in str(value or "").split(",") if x.strip()]


class QBittorrent:
    name = "qBittorrent"

    def __init__(self, url: str, user: str, password: str, transport=None):
        self.c = httpx.Client(base_url=url.rstrip("/"), timeout=15, transport=transport,
                              headers={"Referer": url.rstrip("/")})
        self.user, self.password, self._in = user, password, False

    def _login(self):
        if self._in:
            return
        try:
            r = self.c.post("/api/v2/auth/login", data={"username": self.user, "password": self.password})
        except httpx.HTTPError as e:
            raise TorrentError(f"Can't reach qBittorrent at {self.c.base_url}: {e}") from None
        if r.status_code == 403:
            raise TorrentError("qBittorrent refused the login: too many failed tries, wait a while.")
        if r.status_code != 200 or r.text.strip() not in ("Ok.", ""):
            raise TorrentError("qBittorrent did not accept the user name and password.")
        self._in = True

    def _call(self, method, path, **kw):
        self._login()
        try:
            r = self.c.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise TorrentError(f"qBittorrent: {e}") from None
        if r.status_code != 200:
            raise TorrentError(f"qBittorrent answered {r.status_code} to {path}")
        return r

    def done_with_tag(self, tag: str) -> list[dict]:
        rows = self._call("GET", "/api/v2/torrents/info", params={"filter": "completed"}).json()
        out = []
        for t in rows:
            if tag in _tags(t.get("tags")) and t.get("progress", 0) >= 1:
                path = t.get("content_path") or f"{t.get('save_path', '').rstrip('/')}/{t['name']}"
                out.append({"id": t["hash"], "name": t["name"], "path": path, "tags": _tags(t.get("tags"))})
        return out

    def retag(self, t: dict, remove: str, add: str):
        self._call("POST", "/api/v2/torrents/removeTags", data={"hashes": t["id"], "tags": remove})
        if add:
            self._call("POST", "/api/v2/torrents/addTags", data={"hashes": t["id"], "tags": add})

    def add(self, link: str, torrent: bytes | None, tag: str):
        if torrent is not None:
            self._call("POST", "/api/v2/torrents/add", data={"tags": tag},
                       files={"torrents": ("release.torrent", torrent, "application/x-bittorrent")})
        else:
            self._call("POST", "/api/v2/torrents/add", data={"urls": link, "tags": tag})

    def test(self) -> str:
        v = self._call("GET", "/api/v2/app/version").text
        return f"qBittorrent {v}"


class Transmission:
    name = "Transmission"

    def __init__(self, url: str, user: str, password: str, transport=None):
        url = url.rstrip("/")
        if not url.endswith("/rpc"):
            url += "/transmission/rpc"
        self.url = url
        self.c = httpx.Client(timeout=15, transport=transport, auth=(user, password) if user else None)
        self.sid = ""

    def _rpc(self, method: str, args: dict) -> dict:
        for _ in range(2):
            try:
                r = self.c.post(self.url, json={"method": method, "arguments": args},
                                headers={"X-Transmission-Session-Id": self.sid})
            except httpx.HTTPError as e:
                raise TorrentError(f"Can't reach Transmission at {self.url}: {e}") from None
            if r.status_code == 409:  # first call: Transmission hands out the session id
                self.sid = r.headers.get("X-Transmission-Session-Id", "")
                continue
            if r.status_code == 401:
                raise TorrentError("Transmission did not accept the user name and password.")
            if r.status_code != 200:
                raise TorrentError(f"Transmission answered {r.status_code}")
            data = r.json()
            if data.get("result") != "success":
                raise TorrentError(f"Transmission: {data.get('result')}")
            return data.get("arguments", {})
        raise TorrentError("Transmission kept asking for a new session id.")

    def done_with_tag(self, tag: str) -> list[dict]:
        rows = self._rpc("torrent-get", {"fields": ["id", "hashString", "name", "downloadDir", "percentDone",
                                                    "labels"]}).get("torrents", [])
        return [{"id": t["id"], "name": t["name"], "path": f"{t['downloadDir'].rstrip('/')}/{t['name']}",
                 "tags": _tags(t.get("labels"))}
                for t in rows if tag in _tags(t.get("labels")) and t.get("percentDone", 0) >= 1]

    def retag(self, t: dict, remove: str, add: str):
        labels = [x for x in t.get("tags", []) if x != remove] + ([add] if add and add not in t.get("tags", []) else [])
        self._rpc("torrent-set", {"ids": [t["id"]], "labels": labels})

    def add(self, link: str, torrent: bytes | None, tag: str):
        import base64
        args = {"labels": [tag]}
        if torrent is not None:
            args["metainfo"] = base64.b64encode(torrent).decode()
        else:
            args["filename"] = link
        self._rpc("torrent-add", args)

    def test(self) -> str:
        v = self._rpc("session-get", {"fields": ["version"]}).get("version", "")
        return f"Transmission {v}".strip()


def client_for(settings, transport=None):
    kind = settings.torrent_client
    if not settings.torrent_url:
        raise TorrentError("Set the torrent client's address in Settings.")
    if kind == "qbittorrent":
        return QBittorrent(settings.torrent_url, settings.torrent_user, settings.torrent_password, transport)
    if kind == "transmission":
        return Transmission(settings.torrent_url, settings.torrent_user, settings.torrent_password, transport)
    raise TorrentError(f"Unknown torrent client {kind!r}.")
