import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="dx-test-")
os.environ["DATA_DIR"] = _tmp
os.environ.pop("DATABASE_URL", None)
os.environ["GEMINI_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def analyse(client, scenario_id):
    repo = client.post("/api/repositories/sample", json={"scenario_id": scenario_id})
    assert repo.status_code == 200, repo.text
    res = client.post("/api/analysis/start", json={"repository_id": repo.json()["repository_id"]})
    assert res.status_code == 200, res.text
    return res.json()
