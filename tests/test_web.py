from fastapi.testclient import TestClient

from mediamgr.web import create_app


def test_api_flow(service, media):
    c = TestClient(create_app(service))
    roots = c.get("/api/browse").json()["dirs"]
    assert len(roots) == 3
    assert c.get("/api/browse", params={"path": "/etc"}).status_code == 403
    res = c.post("/api/scan", json={"path": str(media / "source/manual")}).json()
    item = next(i for i in res["items"] if i["name"] == "Spirited Away.mkv")
    hits = c.post("/api/search", json={"kind": "movie", "query": "spirited away"}).json()
    assert hits[0]["title"] == "Spirited Away"
    job = {"path": item["path"], "kind": "movie", "provider": "fake", "id": hits[0]["id"], "subtitles": [], "extras": []}
    plan = c.post("/api/plan", json={"jobs": [job]}).json()[0]
    assert plan["ok"] and plan["target"].endswith("Spirited Away (2001)/Spirited Away (2001).mkv")
    out = c.post("/api/execute", json={"jobs": [job], "mode": "copy"}).json()[0]
    assert out["status"] == "done"
    hist = c.get("/api/history").json()
    assert hist[0]["title"] == "Spirited Away (2001)"
    assert c.post(f"/api/undo/{hist[0]['id']}").json()["status"] == "undone"
