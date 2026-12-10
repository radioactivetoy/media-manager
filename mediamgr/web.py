from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .auth import COOKIE, SESSION_DAYS, Auth
from .organizer import PlanError
from .providers import ProviderError
from .scanner import browse
from .service import Service

STATIC = Path(__file__).parent / "static"


class ScanReq(BaseModel):
    path: str
    auto: bool = True
    recursive: bool = True
    refresh: bool = False  # look up again online (your own picks are kept)


class LoginReq(BaseModel):
    user: str
    password: str


class PasswordReq(BaseModel):
    current: str
    new: str


def image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


POSTER_HOSTS = {"image.tmdb.org", "static.tvmaze.com", "artworks.thetvdb.com", "m.media-amazon.com", "s4.anilist.co",
                "img.anili.st", "assets.fanart.tv"}
class _ImageCache:
    """Recently shown pictures, kept in memory up to a size limit (originals of fanart can be several MB each,
    so counting pictures alone could fill a small NAS's memory)."""

    def __init__(self, max_bytes: int = 96 * 1024 * 1024):
        import threading
        from collections import OrderedDict
        self.max, self.size, self.items, self.lock = max_bytes, 0, OrderedDict(), threading.Lock()

    def get(self, url: str) -> bytes | None:
        with self.lock:
            data = self.items.get(url)
            if data is not None:
                self.items.move_to_end(url)
            return data

    def put(self, url: str, data: bytes):
        with self.lock:
            if url in self.items or len(data) > self.max // 4:
                return
            self.items[url] = data
            self.size += len(data)
            while self.size > self.max:
                self.size -= len(self.items.popitem(last=False)[1])


_poster_cache = _ImageCache()


def placeholder_svg(title: str, seed: str = "") -> bytes:
    """A typographic poster for titles without artwork (and for the offline demo catalog)."""
    import html
    import zlib
    hue = zlib.crc32((title + seed).encode()) % 360
    words, lines, cur = (title or "?").split(), [], ""
    for w in words:
        if len(cur) + len(w) > 11 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    tspans = "".join(f'<tspan x="20" dy="{0 if i == 0 else 34}">{html.escape(t)}</tspan>' for i, t in enumerate(lines[:5]))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="hsl({hue},45%,32%)"/>'
            f'<stop offset="1" stop-color="hsl({(hue + 40) % 360},55%,14%)"/></linearGradient></defs>'
            f'<rect width="200" height="300" fill="url(#g)"/><circle cx="160" cy="70" r="90" fill="hsl({hue},60%,60%)" opacity=".18"/>'
            f'<text y="{250 - 34 * (min(len(lines), 5) - 1)}" font-family="system-ui,sans-serif" font-size="28" font-weight="700" '
            f'fill="#fff" letter-spacing="-0.5">{tspans}</text></svg>').encode()


class SearchReq(BaseModel):
    kind: str
    query: str
    year: int | None = None
    site: str | None = None


class JobsReq(BaseModel):
    jobs: list[dict]
    mode: str | None = None
    title: str | None = None


def create_app(service: Service | None = None, worker: bool = False) -> FastAPI:
    svc = service or Service()
    app = FastAPI(title="Media Manager", version=__version__)
    if worker:
        svc.auto.start()  # watch folders and torrent tags, in the background
    auth = Auth(svc.settings.config_dir)
    app.state.auth = auth
    open_paths = ("/login", "/healthz", "/api/auth/", "/static/")

    @app.middleware("http")
    async def require_login(request: Request, call_next):
        path = request.url.path
        if auth.disabled or path.startswith(open_paths) or path == "/favicon.ico":
            return await call_next(request)
        user = auth.session_user(request.cookies.get(COOKIE))
        if user:
            request.state.user = user
            return await call_next(request)
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Sign in first."}, status_code=401)
        return RedirectResponse("/login", status_code=303)

    def _set_cookie(resp: Response, request: Request, user: str):
        resp.set_cookie(COOKIE, auth.make_session(user), max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")

    @app.get("/login")
    def login_page():
        return FileResponse(STATIC / "login.html")

    @app.get("/api/auth/status")
    def auth_status(request: Request):
        return {"setup": auth.needs_setup(), "disabled": auth.disabled,
                "user": auth.session_user(request.cookies.get(COOKIE)),
                "managed": bool((auth.account() or {}).get("from_env"))}

    @app.post("/api/auth/setup")
    def auth_setup(req: LoginReq, request: Request):
        if not auth.needs_setup():
            raise HTTPException(409, "An account already exists. Sign in instead.")
        try:
            auth.set_password(req.user, req.password)
        except ValueError as e:
            raise HTTPException(400, str(e))
        resp = JSONResponse({"ok": True})
        _set_cookie(resp, request, req.user.strip())
        return resp

    @app.post("/api/auth/login")
    def auth_login(req: LoginReq, request: Request):
        try:
            ok = auth.check(req.user, req.password, request.client.host if request.client else "")
        except PermissionError as e:
            raise HTTPException(429, str(e))
        if not ok:
            raise HTTPException(401, "Wrong user name or password.")
        resp = JSONResponse({"ok": True})
        _set_cookie(resp, request, auth.account()["user"])
        return resp

    @app.post("/api/auth/logout")
    def auth_logout():
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp

    @app.post("/api/password")
    def change_password(req: PasswordReq, request: Request):
        acc = auth.account() or {}
        if acc.get("from_env"):
            raise HTTPException(400, "The password is set by MM_AUTH_PASSWORD in the container settings.")
        if not auth.check(acc.get("user", ""), req.current, request.client.host if request.client else ""):
            raise HTTPException(401, "Current password is wrong.")
        try:
            auth.set_password(acc["user"], req.new)
        except ValueError as e:
            raise HTTPException(400, str(e))
        resp = JSONResponse({"ok": True})
        _set_cookie(resp, request, acc["user"])
        return resp

    @app.get("/api/poster")
    def poster(provider: str, url: str = "", title: str = ""):
        """Posters go through the app: no browser calls to third-party sites, and cached in memory."""
        if provider == "fake" or not url:
            variant = url.split("?v=", 1)[1] if "?v=" in url else ""
            return Response(placeholder_svg(title, "" if variant in ("", "1") else variant), media_type="image/svg+xml",
                            headers={"Cache-Control": "max-age=86400"})
        if url.startswith("local://"):
            path = svc.check_path(url[len("local://"):])
            try:
                data = svc.providers.get("local").image(f"local://{path}")
            except ProviderError:
                raise HTTPException(400, "not a picture")
            return Response(data, media_type=image_type(data), headers={"Cache-Control": "no-cache"})
        host = urlparse(url).hostname or ""
        if host not in POSTER_HOSTS:
            raise HTTPException(400, "not a poster address")
        data = _poster_cache.get(url)
        if data is None:
            try:
                data = svc.providers.image(url, provider)
            except ProviderError:
                # Unreachable image: a placeholder beats a broken picture (not cached, so it retries later).
                return Response(placeholder_svg(title), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})
            _poster_cache.put(url, data)
        return Response(data, media_type=image_type(data), headers={"Cache-Control": "max-age=604800"})

    @app.exception_handler(PermissionError)
    async def _perm(_, e):
        return JSONResponse({"detail": str(e)}, status_code=403)

    @app.exception_handler(FileNotFoundError)
    async def _nf(_, e):
        return JSONResponse({"detail": f"not found: {e}"}, status_code=404)

    @app.exception_handler(ProviderError)
    async def _prov(_, e):
        return JSONResponse({"detail": str(e)}, status_code=502)

    @app.exception_handler(PlanError)
    async def _plan(_, e):
        return JSONResponse({"detail": str(e)}, status_code=400)

    @app.get("/healthz")
    def health():
        return {"ok": True, "version": __version__}

    @app.get("/api/config")
    def get_config(request: Request):
        from .extract import find_tool
        tool = find_tool()
        return {**svc.settings.public(), "version": __version__, "user": getattr(request.state, "user", None),
                "extract_tool": tool[0] if tool else None,
                "auth_disabled": auth.disabled}

    @app.put("/api/config")
    def put_config(changes: dict):
        try:
            svc.settings.update(changes)
        except ValueError as e:
            raise HTTPException(400, str(e))
        svc.settings.save()
        svc.reload()
        return svc.settings.public()

    @app.get("/api/browse")
    def api_browse(path: str | None = None):
        if not path:
            roots = [{"name": f["name"], "kind": f["kind"], "path": str(Path(f["path"]).resolve()), "videos": None,
                      "scanned": bool(svc.cache.scanned(str(Path(f["path"]).resolve()))),
                      "has_dirs": True, "missing": not Path(f["path"]).is_dir()} for f in svc.settings.folder_list()]
            return {"path": None, "parent": None, "dirs": roots, "videos": []}
        p = svc.check_path(path)
        out = browse(p, ignore=svc.ignored)
        for d in out["dirs"]:
            d["scanned"] = bool(svc.cache.scanned(d["path"]))
        out["scanned"] = svc.cache.scanned(str(p))
        # Breadcrumb from the configured root down to here, with friendly names for the roots.
        named = {Path(f["path"]).resolve(): f["name"] for f in svc.settings.folder_list()}
        root = max((r for r in svc.roots() if p == r or p.is_relative_to(r)), key=lambda r: len(r.parts))
        crumbs, cur = [], p
        while True:
            crumbs.append({"name": named.get(cur, cur.name), "path": str(cur)})
            if cur == root:
                break
            cur = cur.parent
        out["crumbs"] = crumbs[::-1]
        out["name"] = crumbs[0]["name"]
        out["total_videos"] = sum(d["videos"] for d in out["dirs"]) + len(out["videos"])
        if p in svc.roots():
            out["parent"] = None
        return out

    @app.post("/api/scan")
    def api_scan(req: ScanReq):
        return svc.scan_and_match(req.path, req.auto, req.recursive, req.refresh)

    @app.post("/api/state")
    def api_state(req: dict):
        """Remember picks, numbering and ticks made in the page (kept in /config, never in the media folders)."""
        return {"saved": svc.remember(req.get("items") or [])}

    @app.get("/api/auto")
    def api_auto():
        return {**svc.auto.status(), "log": svc.auto.log(30), "waiting": svc.auto.waiting()}

    @app.post("/api/auto/run")
    def api_auto_run():
        if not svc.auto.enabled():
            raise HTTPException(400, "Turn on Watch for a folder, or set up a torrent client, first.")
        return {"runs": svc.auto.run_once()}

    @app.post("/api/torrent/test")
    def api_torrent_test():
        from .torrents import TorrentError, client_for
        try:
            c = client_for(svc.settings)
            msg = c.test()
            n = len(c.done_with_tag(svc.settings.torrent_tag))
        except TorrentError as e:
            raise HTTPException(400, str(e))
        return {"message": f"Connected to {msg}. {n} finished torrent{'s' if n != 1 else ''} tagged "
                           f"\"{svc.settings.torrent_tag}\" right now."}

    @app.post("/api/feeds/test")
    def api_feeds_test(req: dict):
        from .feeds import FeedError, Feeds
        name = str(req.get("name") or "")
        feed = next((f for f in svc.settings.feeds if f["name"].lower() == name.lower()), None)
        if not feed:
            raise HTTPException(400, "Save the settings first, then test the feed.")
        try:
            return {"message": f"{feed['name']}: {Feeds([feed]).test(feed)}"}
        except FeedError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/feeds/search")
    def api_feeds_search(req: dict):
        import re as _re
        from .feeds import FeedError, Feeds
        show = _re.sub(r"\s*\(\d{4}\)\s*$", "", str(req.get("show") or "")).strip()
        if not show:
            raise HTTPException(400, "Which show?")
        season = req.get("season")
        eps = [int(e) for e in req.get("episodes") or []]
        try:
            results, notes = Feeds(svc.settings.feeds).search_episodes(show, int(season) if season else None, eps)
        except FeedError as e:
            raise HTTPException(400, str(e))
        svc.found = {str(i): r for i, r in enumerate(results)}  # grab by number: the browser never names a URL
        return {"results": [{"id": i, **{k: r[k] for k in ("title", "feed", "size", "seeders", "date")}}
                            for i, r in enumerate(results)], "notes": notes}

    @app.post("/api/feeds/grab")
    def api_feeds_grab(req: dict):
        from .feeds import FeedError, Feeds
        from .torrents import TorrentError, client_for
        r = getattr(svc, "found", {}).get(str(req.get("id")))
        if not r:
            raise HTTPException(400, "Search again, then pick a release.")
        try:
            client = client_for(svc.settings)
            kind, data = Feeds(svc.settings.feeds).fetch_torrent(r["link"])
            client.add(r["link"], data, svc.settings.torrent_tag)
        except (FeedError, TorrentError) as e:
            raise HTTPException(400, str(e))
        return {"message": f"Sent to {client.name} tagged \"{svc.settings.torrent_tag}\". It is sorted when it finishes "
                           f"if Automatic sorting is on."}

    @app.post("/api/rematch")
    def api_rematch(req: dict):
        paths = [str(svc.check_path(p)) for p in req.get("paths") or []]
        return {"items": svc.rematch(paths)}

    @app.post("/api/ignore")
    def api_ignore(req: dict):
        paths = [str(svc.check_path(p)) for p in req.get("paths") or []]
        return {"ignored": svc.ignored.add(paths)}

    @app.post("/api/unignore")
    def api_unignore(req: dict):
        return {"returned": svc.ignored.remove(req.get("paths") or [])}

    @app.get("/api/ignored")
    def api_ignored(path: str):
        return svc.ignored.under(str(svc.check_path(path)))

    @app.get("/api/health")
    def api_health_last():
        return svc.health.last() or {}

    @app.post("/api/health/check")
    def api_health_check(req: dict):
        report = svc.health.check(req.get("libraries") or None, naming=req.get("naming", True),
                                  online=bool(req.get("online")),
                                  paths=[str(svc.check_path(p)) for p in req.get("paths") or []] or None)
        svc.health.save_last(report)
        return report

    @app.post("/api/health/repair")
    def api_health_repair(req: dict):
        paths = [str(svc.check_path(p)) for p in req.get("paths") or []] or None
        out = svc.health.repair(req.get("ids") or [], paths)
        report = svc.health.check(paths=paths, naming=req.get("naming", True))
        svc.health.save_last(report)
        return {**out, "report": report}

    @app.get("/api/cache")
    def api_cache_stats():
        return svc.cache.stats()

    @app.delete("/api/cache")
    def api_cache_clear():
        return {"cleared": svc.cache.clear()}

    @app.post("/api/search")
    def api_search(req: SearchReq):
        if req.kind not in ("movie", "tv"):
            raise HTTPException(400, "kind must be movie or tv")
        return [m.to_dict() for m in svc.providers.search(req.kind, req.query, req.year, req.site or None)]

    @app.post("/api/check-keys")
    def check_keys():
        names = [n for n in ("tmdb", "tvdb", "tvmaze", "trakt", "omdb", "anilist") if svc.providers.configured(n)]
        out = {n: svc.providers.check(n) for n in names}
        out["fanart"] = svc.providers.check("fanart")
        return out

    @app.get("/api/sites")
    def api_sites():
        out = {"sites": svc.providers.sites(), "fanart": bool(svc.settings.fanart_api_key)}
        for kind in ("movie", "tv"):
            try:
                out[kind] = svc.providers.choice(kind)
            except ProviderError as e:
                out[kind] = None
                out[kind + "_error"] = str(e)
        return out

    @app.post("/api/details")
    def api_details(job: dict):
        """Everything gathered for one file: the site's metadata, artwork, the .nfo text and the files it will write."""
        svc.check_path(job["path"])
        if job["kind"] == "movie":
            meta, episodes = svc.providers.movie(job["provider"], job["id"]), []
        else:
            meta = svc.providers.show(job["provider"], job["id"])
            p = svc.providers.get(job["provider"])
            episodes = [asdict(p.episode(meta.id, job.get("season") or 0, e)) for e in job.get("episodes") or []]
        out = {"kind": job["kind"], "site": job["provider"], "meta": asdict(meta), "episodes": episodes,
               "art_note": svc.providers.art_status(job["kind"], meta)}
        try:
            plan = svc.organizer.plan(job)
            out["plan"] = plan.to_dict()
            out["nfo"] = [{"path": o.dst, "text": o.content.decode("utf-8", "replace")} for o in plan.ops if o.kind == "nfo"]
        except (PlanError, ProviderError) as e:
            out["plan_error"] = str(e)
        return out

    @app.get("/api/artwork")
    def api_artwork(kind: str, provider: str, id: str, refresh: bool = False):
        """Every image found for one title on every artwork site, so the user can pick another poster, fanart, logo..."""
        if refresh:
            svc.providers.forget_art(kind, provider, id)
        return svc.providers.art_options(kind, provider, id)

    @app.put("/api/artwork")
    def api_set_artwork(req: dict):
        try:
            chosen = svc.providers.set_art_choice(req["kind"], req["provider"], str(req["id"]), req["type"], req.get("url"))
        except KeyError as e:
            raise HTTPException(400, f"missing {e}")
        return {"chosen": chosen}

    @app.get("/api/presets")
    def api_presets():
        from . import naming
        builtin = [{"id": k, **v} for k, v in naming.PRESETS.items()]
        return {"builtin": builtin, "custom": svc.settings.custom_presets, "fields": naming.FIELDS,
                "active": svc.settings.naming_preset}

    @app.post("/api/naming/preview")
    def api_naming_preview(req: dict):
        """What the two sample titles would be called with these templates (or why the template is broken)."""
        from . import naming
        out = {}
        for kind, key in (("movie", "movie_template"), ("episode", "episode_template")):
            try:
                rel = naming.check_template(kind, req.get(key, ""))
                out[kind] = {"ok": True, "path": ("Movies/" if kind == "movie" else "TV/") + rel + ".mkv"}
            except ValueError as e:
                out[kind] = {"ok": False, "error": str(e)}
        return out

    @app.post("/api/mediainfo")
    def api_mediainfo(req: dict):
        """Resolution, codecs, HDR and audio/subtitle tracks of each video, read from the file itself."""
        out = {}
        for path in (req.get("paths") or [])[:100]:
            try:
                out[path] = svc.media(path)
            except (PermissionError, FileNotFoundError) as e:
                out[path] = {"error": str(e)}
        return out

    @app.post("/api/plan")
    def api_plan(req: JobsReq):
        return svc.plan(req.jobs)

    @app.post("/api/execute")
    def api_execute(req: JobsReq):
        return svc.execute(req.jobs, req.mode)

    @app.post("/api/jobs")
    def api_job_start(req: JobsReq):
        """Sort in the background: returns at once with the job; follow it with GET /api/jobs/{id}."""
        try:
            return svc.jobs.submit(req.jobs, req.mode, req.title)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/extract")
    def api_extract(req: dict):
        """Unpack a compressed release in the background; scan the folder again once the job is done."""
        folder = svc.check_path(str(req.get("folder") or ""))
        if not folder.is_dir():
            raise HTTPException(400, "Give the folder that holds the archive.")
        return svc.jobs.submit_extract(str(folder))

    @app.get("/api/jobs")
    def api_jobs():
        return {"jobs": svc.jobs.list(), "active": svc.jobs.active()}

    @app.get("/api/jobs/{job_id}")
    def api_job(job_id: str):
        job = svc.jobs.get(job_id)
        if not job:
            raise HTTPException(404, "No such job (finished jobs are kept for a while, then forgotten).")
        return job

    @app.post("/api/jobs/{job_id}/cancel")
    def api_job_cancel(job_id: str):
        job = svc.jobs.cancel(job_id)
        if not job:
            raise HTTPException(404, "No such job.")
        return job

    @app.delete("/api/jobs")
    def api_jobs_clear():
        return {"cleared": svc.jobs.clear()}

    @app.get("/api/history")
    def api_history():
        return svc.organizer.history()

    @app.post("/api/undo/{entry_id}")
    def api_undo(entry_id: str):
        return svc.undo(entry_id)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
