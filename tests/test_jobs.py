import time

from fastapi.testclient import TestClient

from mediamgr.jobs import Jobs
from mediamgr.web import create_app


def _wait(jobs, jid, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        j = jobs.get(jid)
        if j["state"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def _jobs_for(service, media, n):
    res = service.scan_and_match(str(media / "source/complete"))
    out = []
    for it in res["items"]:
        m = it["match"]
        if m and m["kind"] == "movie" and not it["guess"]["part"]:
            out.append({"path": it["path"], "kind": "movie", "provider": m["provider"], "id": m["id"],
                        "subtitles": it["subtitles"], "extras": it["extras"]})
        if len(out) == n:
            return out
    return out


def test_sort_job_runs_in_background_and_reports_each_file(service, media):
    specs = _jobs_for(service, media, 3)
    job = service.jobs.submit(specs, "copy")
    assert job["state"] in ("queued", "running") and job["total"] == 3
    done = _wait(service.jobs, job["id"])
    assert done["state"] == "done" and done["done"] == 3
    assert done["counts"]["done"] == 3 and all(r["status"] == "done" for r in done["results"])
    assert len(service.organizer.history()) == 3
    # finished jobs survive a restart, a running one would show as interrupted
    again = Jobs(service)
    assert again.get(job["id"])["state"] == "done"


def test_cancel_stops_before_the_next_file(service, media, monkeypatch):
    specs = _jobs_for(service, media, 4)
    real = service.execute

    def slow(jobs, mode=None):
        time.sleep(0.3)
        return real(jobs, mode)
    monkeypatch.setattr(service, "execute", slow)
    job = service.jobs.submit(specs, "copy")
    time.sleep(0.1)
    service.jobs.cancel(job["id"])
    done = _wait(service.jobs, job["id"])
    assert done["state"] == "cancelled" and 1 <= done["done"] < 4


def test_jobs_api(service, media):
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "nestor", "password": "long enough pw"})
    specs = _jobs_for(service, media, 1)
    assert c.post("/api/jobs", json={"jobs": [], "mode": "copy"}).status_code == 400
    assert c.post("/api/jobs", json={"jobs": specs, "mode": "teleport"}).status_code == 400
    jid = c.post("/api/jobs", json={"jobs": specs, "mode": "copy", "title": "One movie"}).json()["id"]
    _wait(service.jobs, jid)
    lst = c.get("/api/jobs").json()
    assert lst["active"] == 0 and lst["jobs"][0]["title"] == "One movie" and "results" not in lst["jobs"][0]
    assert c.get(f"/api/jobs/{jid}").json()["results"][0]["status"] == "done"
    assert c.get("/api/jobs/nope").status_code == 404
    assert c.delete("/api/jobs").json()["cleared"] == 1
