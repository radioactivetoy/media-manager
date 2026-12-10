"""Search the feeds you set up yourself (Torznab: Prowlarr, Jackett, a private tracker; or a plain RSS feed).

The app ships with no sites and knows nothing about any of them: you paste a feed address, and it asks that
address for releases. Results are only ever sent to your torrent client when you pick one.
"""
from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

FEED_KINDS = ("torznab", "rss")


class FeedError(Exception):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _with_params(url: str, params: dict) -> str:
    u = urlparse(url)
    q = dict(parse_qsl(u.query, keep_blank_values=True))
    q.update({k: v for k, v in params.items() if v not in (None, "")})
    return urlunparse(u._replace(query=urlencode(q)))


def parse_items(xml_text: str, feed: str = "") -> list[dict]:
    """Releases from a Torznab or RSS document."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise FeedError("The feed did not answer with RSS/XML (wrong address or API key?).") from None
    if _local(root.tag) == "error":
        raise FeedError(f"The feed said: {root.get('description') or root.get('code') or 'error'}")
    out = []
    for it in root.iter("item"):
        d: dict = {"feed": feed, "attrs": {}}
        for ch in it:
            n = _local(ch.tag)
            if n == "title":
                d["title"] = (ch.text or "").strip()
            elif n == "link":
                d["link"] = (ch.text or "").strip()
            elif n == "pubDate":
                d["date"] = (ch.text or "").strip()
            elif n == "size":
                d["size"] = _int(ch.text)
            elif n == "enclosure":
                d["enclosure"] = ch.get("url") or ""
                d.setdefault("size", _int(ch.get("length")))
            elif n == "attr" and ch.get("name"):
                d["attrs"].setdefault(ch.get("name"), ch.get("value"))
        a = d.pop("attrs")
        link = a.get("magneturl") or d.get("enclosure") or d.get("link") or ""
        if not d.get("title") or not link:
            continue
        out.append({"feed": feed, "title": d["title"], "link": link, "date": d.get("date", ""),
                    "size": _int(a.get("size")) or d.get("size") or 0, "seeders": _int(a.get("seeders")),
                    "peers": _int(a.get("peers")), "hash": (a.get("infohash") or "").lower()})
    return out


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


def matches(title: str, show: str, season: int | None, episodes: list[int] | None) -> bool:
    """Is this release title for this show (and season/episode)? Used for RSS feeds, and to double-check Torznab."""
    t = " ".join(_words(title))
    if not all(w in t.split() for w in _words(show)):
        return False
    if season is None:
        return True
    s_ok = re.search(rf"\bs0*{season}\b|\bs0*{season}e\d+|\bseason {season}\b|\b{season}x\d+", t) is not None
    if not s_ok:
        return False
    if episodes:
        eps = "|".join(str(e) for e in episodes)
        pat = rf"s0*{season}e0*({eps})\b|\b{season}x0*({eps})\b"
        if not re.search(pat, t):
            # a whole-season pack has the season but no episode number at all
            return re.search(r"\bs0*\d+e\d+|\b\d+x\d+", t) is None
    return True


class Feeds:
    def __init__(self, feeds: list[dict], transport=None):
        self.feeds = [f for f in feeds if f.get("url")]
        self.c = httpx.Client(timeout=25, transport=transport, follow_redirects=True)

    def _get(self, f: dict, params: dict) -> str:
        url = _with_params(f["url"], {**params, "apikey": f.get("apikey")})
        try:
            r = self.c.get(url)
        except httpx.HTTPError as e:
            raise FeedError(f"{f['name']}: can't reach the feed ({type(e).__name__}).") from None
        if r.status_code in (401, 403):
            raise FeedError(f"{f['name']}: the feed refused the API key.")
        if r.status_code != 200:
            raise FeedError(f"{f['name']}: the feed answered {r.status_code}.")
        return r.text

    def test(self, f: dict) -> str:
        if f.get("kind") == "rss":
            n = len(parse_items(self._get(f, {}), f["name"]))
            return f"{n} release{'s' if n != 1 else ''} in the feed."
        xml = self._get(f, {"t": "caps"})
        try:
            root = ET.fromstring(xml)
        except ET.ParseError:
            raise FeedError(f"{f['name']}: not a Torznab feed (wrong address or API key?).") from None
        if _local(root.tag) == "error":
            raise FeedError(f"{f['name']}: {root.get('description') or 'error'}")
        tv = any(_local(e.tag) == "tv-search" and e.get("available") == "yes" for e in root.iter())
        return "Connected." + ("" if tv else " This feed says it can't search TV shows.")

    def search_episodes(self, show: str, season: int | None, episodes: list[int] | None) -> tuple[list[dict], list[str]]:
        results, notes = [], []
        if not self.feeds:
            raise FeedError("Add a feed in Settings first.")
        for f in self.feeds:
            try:
                if f.get("kind") == "rss":
                    items = parse_items(self._get(f, {}), f["name"])
                else:
                    items = []
                    queries = [{"ep": e} for e in episodes[:6]] if episodes and len(episodes) <= 6 else [{}]
                    for extra in queries:
                        items += parse_items(self._get(f, {"t": "tvsearch", "q": show, "season": season, **extra}),
                                             f["name"])
                results += [i for i in items if matches(i["title"], show, season, episodes)]
            except FeedError as e:
                notes.append(str(e))
        seen, out = set(), []
        for r in sorted(results, key=lambda r: (-(r["seeders"] or 0), -r["size"])):
            key = r["hash"] or r["link"]
            if key not in seen:
                seen.add(key)
                out.append(r)
        return out, notes

    def fetch_torrent(self, link: str) -> tuple[str, bytes | None]:
        """("magnet", None) for a magnet link, else ("file", bytes) so the torrent client needn't reach the feed."""
        if link.startswith("magnet:"):
            return "magnet", None
        if not link.startswith(("http://", "https://")):
            raise FeedError("That release has no link the app can use.")
        try:
            r = self.c.get(link)
        except httpx.HTTPError as e:
            raise FeedError(f"Can't download the .torrent ({type(e).__name__}).") from None
        if r.status_code != 200 or not r.content:
            raise FeedError(f"The feed answered {r.status_code} when asked for the .torrent.")
        if r.content[:1] != b"d":  # a bencoded torrent starts with a dictionary
            raise FeedError("The link did not give a .torrent file.")
        return "file", r.content


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()
