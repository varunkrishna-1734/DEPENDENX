from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_create_payment_reports_success():
    res = client.post("/payments", json={"order_id": "o-1", "amount": 25.0})
    assert res.status_code == 200
    body = res.json()
    assert body["payment_status"] == "success"
    assert body["transaction_id"].startswith("txn-")


def test_unknown_payment_is_404():
    assert client.get("/payments/txn-missing").status_code == 404
