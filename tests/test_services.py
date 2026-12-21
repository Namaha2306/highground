"""API tests for all four microservices, using an in-memory MongoDB (mongomock).

Run from the project root:  pip install -r tests/requirements.txt && pytest -q tests
"""
import importlib.util
import pathlib
import sys

import mongomock
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "services"
sys.path.insert(0, str(ROOT / "common"))
import common  # noqa: E402


def load(service):
    spec = importlib.util.spec_from_file_location(f"svc_{service}", ROOT / service / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app.test_client()


@pytest.fixture()
def clients():
    common._client = mongomock.MongoClient()
    return {name: load(name) for name in ("auth", "hazards", "safety", "help")}


def register(auth, email, name="Alex", suburb="Toowong"):
    res = auth.post("/api/auth/register", json={"name": name, "email": email, "password": "secret123", "suburb": suburb})
    assert res.status_code == 201, res.json
    return {"Authorization": f"Bearer {res.json['token']}"}, res.json["user"]


def test_health_and_served_by(clients):
    for name, client in clients.items():
        res = client.get("/healthz")
        assert res.status_code == 200
        assert res.headers["X-Served-By"].startswith(f"{name}/")
        assert client.get("/livez").status_code == 200


def test_auth_register_login_me(clients):
    auth = clients["auth"]
    headers, user = register(auth, "alex@example.com")
    assert user["suburb"] == "Toowong"
    assert auth.post("/api/auth/register", json={"name": "A", "email": "alex@example.com",
                                                 "password": "secret123", "suburb": "Toowong"}).status_code == 409
    assert auth.post("/api/auth/register", json={"name": "B", "email": "bad", "password": "secret123",
                                                 "suburb": "Toowong"}).status_code == 400
    assert auth.post("/api/auth/register", json={"name": "B", "email": "b@x.com", "password": "short",
                                                 "suburb": "Toowong"}).status_code == 400
    assert auth.post("/api/auth/login", json={"email": "alex@example.com", "password": "wrong"}).status_code == 401
    ok = auth.post("/api/auth/login", json={"email": "ALEX@example.com", "password": "secret123"})
    assert ok.status_code == 200 and ok.json["user"]["name"] == "Alex"
    assert auth.get("/api/auth/me", headers=headers).json["user"]["name"] == "Alex"
    assert auth.get("/api/auth/me").status_code == 401
    assert auth.get("/api/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    demo = auth.post("/api/auth/login", json={"email": "demo@highground.app", "password": "flood2026"})
    assert demo.status_code == 200


def test_hazards_full_flow(clients):
    alex_h, alex = register(clients["auth"], "alex@example.com")
    bo_h, _ = register(clients["auth"], "bo@example.com", name="Bo")
    hz = clients["hazards"]

    seeded = hz.get("/api/hazards").json["hazards"]
    assert len(seeded) == 6 and seeded[0]["severity"] == 3

    assert hz.post("/api/hazards", json={"type": "flooded_road"}).status_code == 401
    bad = hz.post("/api/hazards", headers=alex_h, json={"type": "x", "suburb": "Toowong", "severity": 2, "description": "water"})
    assert bad.status_code == 400
    made = hz.post("/api/hazards", headers=alex_h, json={
        "type": "flooded_road", "suburb": "Toowong", "severity": 3,
        "description": "Coronation Dr under water", "lat": -27.48, "lng": 152.99})
    assert made.status_code == 201
    hid = made.json["hazard"]["id"]
    assert made.json["hazard"]["reporter_id"] == alex["id"]

    assert hz.post(f"/api/hazards/{hid}/confirm", headers=alex_h).status_code == 400  # own report
    assert hz.post(f"/api/hazards/{hid}/confirm", headers=bo_h).json["hazard"]["confirm_count"] == 1
    assert hz.post(f"/api/hazards/{hid}/confirm", headers=bo_h).json["hazard"]["confirm_count"] == 1  # once only
    assert hz.post("/api/hazards/seed-hz-1/confirm", headers=bo_h).status_code == 200  # example report

    only_toowong = hz.get("/api/hazards?suburb=Toowong").json["hazards"]
    assert [h["id"] for h in only_toowong] == [hid]
    stats = hz.get("/api/hazards/stats").json
    assert stats["active_total"] == 7

    assert hz.delete(f"/api/hazards/{hid}", headers=bo_h).status_code == 403
    assert hz.post(f"/api/hazards/{hid}/clear", headers=bo_h).json["hazard"]["status"] == "cleared"
    assert hid not in [h["id"] for h in hz.get("/api/hazards").json["hazards"]]
    assert hid in [h["id"] for h in hz.get("/api/hazards?status=all").json["hazards"]]
    assert hz.delete(f"/api/hazards/{hid}", headers=alex_h).status_code == 200
    assert hz.post(f"/api/hazards/{hid}/clear", headers=bo_h).status_code == 404


def test_safety_checkins(clients):
    alex_h, _ = register(clients["auth"], "alex@example.com", suburb="Rocklea")
    sf = clients["safety"]
    assert sf.post("/api/checkins", headers=alex_h, json={"status": "maybe"}).status_code == 400
    assert sf.post("/api/checkins", headers=alex_h, json={"status": "need_help", "note": "water rising"}).status_code == 201
    assert sf.post("/api/checkins", headers=alex_h, json={"status": "safe"}).status_code == 201  # replaces
    mine = sf.get("/api/checkins/me", headers=alex_h).json["checkin"]
    assert mine["status"] == "safe" and mine["suburb"] == "Rocklea"
    assert len(sf.get("/api/checkins?q=alex").json["checkins"]) == 1
    assert len(sf.get("/api/checkins?q=rocklea").json["checkins"]) == 2  # Alex + one example
    summary = sf.get("/api/checkins/summary").json
    assert summary["total"] == 4 and summary["counts"]["safe"] == 2


def test_help_board(clients):
    alex_h, _ = register(clients["auth"], "alex@example.com")
    bo_h, _ = register(clients["auth"], "bo@example.com", name="Bo")
    cy_h, _ = register(clients["auth"], "cy@example.com", name="Cy")
    hp = clients["help"]
    assert len(hp.get("/api/help").json["requests"]) == 3
    assert hp.post("/api/help", headers=alex_h, json={"kind": "sandbags", "suburb": "Toowong",
                                                      "details": "need bags", "people": 99}).status_code == 400
    made = hp.post("/api/help", headers=alex_h, json={"kind": "sandbags", "suburb": "Toowong",
                                                      "details": "10 sandbags for the garage", "people": 2})
    assert made.status_code == 201
    rid = made.json["request"]["id"]
    assert hp.post(f"/api/help/{rid}/claim", headers=alex_h).status_code == 400  # own request
    assert hp.post(f"/api/help/{rid}/complete", headers=alex_h).status_code == 400  # not claimed yet
    claimed = hp.post(f"/api/help/{rid}/claim", headers=bo_h)
    assert claimed.json["request"]["volunteer_name"] == "Bo"
    assert hp.post(f"/api/help/{rid}/claim", headers=cy_h).status_code == 409  # already taken
    assert hp.post(f"/api/help/{rid}/complete", headers=cy_h).status_code == 403
    assert hp.post(f"/api/help/{rid}/complete", headers=bo_h).json["request"]["status"] == "done"
    assert hp.get("/api/help/summary").json["counts"] == {"open": 3, "claimed": 0, "done": 1}
    assert hp.post("/api/help/seed-hp-1/claim", headers=cy_h).status_code == 200


def test_database_failover_returns_503_not_crash(clients, monkeypatch):
    """While MongoDB elects a new primary, requests get a clear 503 and the pod stays ready."""
    from pymongo.errors import ServerSelectionTimeoutError
    hz = clients["hazards"]
    assert hz.get("/api/hazards").status_code == 200          # setup done, pod is ready
    db = common.get_db("highground_hazards")

    def boom(*args, **kwargs):
        raise ServerSelectionTimeoutError("no primary available")

    monkeypatch.setattr(type(db["hazards"]), "find", boom)
    res = hz.get("/api/hazards")
    assert res.status_code == 503
    assert "switching over" in res.json["error"]
    assert hz.get("/healthz").status_code == 200                # still ready during failover
