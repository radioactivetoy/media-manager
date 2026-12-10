from __future__ import annotations

import base64
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .organizer import PlanError
from .providers import ProviderError
from .scanner import browse
from .service import Service

STATIC = Path(__file__).parent / "static"


class ScanReq(BaseModel):
    path: str
    auto: bool = True


class SearchReq(BaseModel):
    kind: str
    query: str
    year: int | None = None


class JobsReq(BaseModel):
    jobs: list[dict]
    mode: str | None = None


def create_app(service: Service | None = None) -> FastAPI:
    svc = service or Service()
    app = FastAPI(title="Media Manager", version=__version__)
    user, password = os.environ.get("MM_AUTH_USER"), os.environ.get("MM_AUTH_PASSWORD")

    @app.middleware("http")
    async def basic_auth(request: Request, call_next):
        if user and password and request.url.path != "/healthz":
            ok = False
            header = request.headers.get("authorization", "")
            if header.lower().startswith("basic "):
                try:
                    u, _, p = base64.b64decode(header[6:]).decode().partition(":")
                    ok = secrets.compare_digest(u, user) and secrets.compare_digest(p, password)
                except Exception:
                    ok = False
            if not ok:
                return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="mediamgr"'})
        return await call_next(request)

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
    def get_config():
        return {**svc.settings.public(), "version": __version__}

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
            roots = [{"name": label, "path": str(p), "videos": None}
                     for label, p in zip([*["Source: " + d for d in svc.settings.source_dirs], "Movies library", "TV library"], svc.roots())
                     if p.exists()]
            return {"path": None, "parent": None, "dirs": roots, "videos": []}
        p = svc.check_path(path)
        out = browse(p)
        if p in svc.roots():
            out["parent"] = None
        return out

    @app.post("/api/scan")
    def api_scan(req: ScanReq):
        return svc.scan_and_match(req.path, req.auto)

    @app.post("/api/search")
    def api_search(req: SearchReq):
        if req.kind not in ("movie", "tv"):
            raise HTTPException(400, "kind must be movie or tv")
        return [m.to_dict() for m in svc.providers.search(req.kind, req.query, req.year)]

    @app.post("/api/plan")
    def api_plan(req: JobsReq):
        return svc.plan(req.jobs)

    @app.post("/api/execute")
    def api_execute(req: JobsReq):
        return svc.execute(req.jobs, req.mode)

    @app.get("/api/history")
    def api_history():
        return svc.organizer.history()

    @app.post("/api/undo/{entry_id}")
    def api_undo(entry_id: str):
        return svc.organizer.undo(entry_id)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
