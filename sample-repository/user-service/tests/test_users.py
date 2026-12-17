from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_unknown_user_is_404():
    assert client.get("/users/9999").status_code == 404
