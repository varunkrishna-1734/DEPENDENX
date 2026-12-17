from unittest import mock

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_order_is_confirmed_when_payment_succeeds():
    fake_user = mock.Mock(json=lambda: {"id": 1, "email": "a@example.com"})
    fake_payment = mock.Mock(json=lambda: {"transaction_id": "txn-00001", "payment_status": "success"})
    with mock.patch("httpx.get", return_value=fake_user), mock.patch("httpx.post", return_value=fake_payment):
        res = client.post("/orders", json={"user_id": 1, "items": ["book"], "total": 12.5})
    assert res.status_code == 200
    assert res.json()["transaction_id"] == "txn-00001"
