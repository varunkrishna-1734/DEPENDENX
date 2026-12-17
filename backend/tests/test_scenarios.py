"""End-to-end checks for the four demo scenarios through the public API."""
from .conftest import analyse


def svc(r, sid):
    return next(s for s in r["services"] if s["id"] == sid)


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_samples_listed(client):
    ids = {s["id"] for s in client.get("/api/samples").json()}
    assert len(ids) == 4


def test_scenario1_breaking_api(client):
    r = analyse(client, "scenario-1-breaking-api")
    assert r["risk_level"] == "HIGH" and r["risk"]["score"] >= 60
    assert svc(r, "order-service")["confidence"] == "CONFIRMED"
    assert svc(r, "notification-service")["confidence"] == "CONFIRMED"
    assert svc(r, "user-service")["impact"] == "NONE"
    assert r["tests"] and r["remediation"]


def test_scenario2_non_breaking(client):
    r = analyse(client, "scenario-2-non-breaking")
    assert r["risk_level"] == "LOW" and r["risk"]["score"] == 0
    assert svc(r, "order-service")["confidence"] in {"UNLIKELY", "NONE"}


def test_scenario3_db_column(client):
    r = analyse(client, "scenario-3-db-column")
    assert r["risk_level"] == "HIGH"
    assert svc(r, "notification-service")["confidence"] == "CONFIRMED"
    assert svc(r, "order-service")["confidence"] != "CONFIRMED"


def test_scenario4_indirect(client):
    r = analyse(client, "scenario-4-indirect")
    assert svc(r, "order-service")["confidence"] == "CONFIRMED"
    n = svc(r, "notification-service")
    assert n["impact"] == "INDIRECT" and n["confidence"] == "POSSIBLE"


def test_ai_never_invents_services(client):
    r = analyse(client, "scenario-1-breaking-api")
    known = {s["id"] for s in r["services"]}
    assert set(r["explanation"].get("mentioned_services", known)) <= known
    assert r["explanation"]["generated_by"]
