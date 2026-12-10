"""Regression tests for the issues found in the December 2026 code review."""
import pytest
from fastapi.testclient import TestClient

from mediamgr.auth import COOKIE
from mediamgr.config import Settings
from mediamgr.web import _ImageCache, create_app


def test_rejected_settings_change_nothing():
    s = Settings()
    with pytest.raises(ValueError):
        # the first change is fine, the second is not: neither may stick
        s.update({"language": "es-ES", "mode": "teleport"})
    assert s.language == "en-US" and s.mode == "move"
    s.update({"language": "es-ES", "mode": "copy"})
    assert s.language == "es-ES" and s.mode == "copy"


def test_damaged_cookie_is_signed_out_not_an_error(service):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "nestor", "password": "long enough pw"})
    for bad in ("x.y", "bm90IGEgdG9rZW4.zz", "w6k.abc", "...", "%%%.abc", "_w.abc"):
        c.cookies.clear()
        c.cookies.set(COOKIE, bad)
        assert c.get("/api/config").status_code == 401


def test_image_cache_is_bounded_by_size():
    cache = _ImageCache(max_bytes=1000)
    for i in range(20):
        cache.put(f"u{i}", b"x" * 200)
    assert cache.size <= 1000
    assert cache.get("u19") is not None and cache.get("u0") is None
    cache.put("huge", b"x" * 600)  # bigger than a quarter of the cache: not kept
    assert cache.get("huge") is None


def test_scan_survives_a_file_vanishing(service, media, monkeypatch):
    from pathlib import Path
    from mediamgr import scanner
    real_stat = Path.stat
    victim = next((media / "source").rglob("*.mkv"))

    def flaky(self, *a, **k):
        if self == victim and not k:  # is_file() still sees it; reading its size fails
            raise FileNotFoundError(str(self))
        return real_stat(self, *a, **k)
    monkeypatch.setattr(Path, "stat", flaky)
    res = scanner.scan(media / "source")
    assert res["items"] and all(i.path != str(victim) for i in res["items"])
