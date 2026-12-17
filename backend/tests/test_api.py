import io
import shutil
import zipfile

from app import config
from app.utils.archive import copy_tree_filtered

from .conftest import analyse


def _zip_dir(root):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in root.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(root).as_posix())
    return buf.getvalue()


def test_ids_history_reports_dependencies(client):
    r = analyse(client, "scenario-1-breaking-api")
    aid = r["analysis_id"]
    assert aid.startswith("DX-")
    assert client.get(f"/api/analysis/{aid}").json()["analysis_id"] == aid
    assert client.get("/api/analysis/latest").status_code == 200
    g = client.get(f"/api/dependencies/{aid}").json()
    assert g["nodes"] and g["edges"]
    assert client.get(f"/api/impact/{aid}").json()["affected_services"]
    for fmt, mark in (("md", "# DependenX"), ("html", "<!doctype html>"), ("json", "{")):
        res = client.get(f"/api/reports/{aid}?format={fmt}")
        assert res.status_code == 200 and mark in res.text
    assert any(h["analysis_id"] == aid for h in client.get("/api/history").json())
    d = client.get("/api/dashboard").json()
    assert d["totals"]["analyses"] >= 1 and d["latest"]


def test_compare(client):
    a = analyse(client, "scenario-1-breaking-api")["analysis_id"]
    b = analyse(client, "scenario-2-non-breaking")["analysis_id"]
    c = client.get(f"/api/history/compare?a={a}&b={b}").json()
    assert c["score_delta"] < 0 and c["level_changed"]
    assert client.get(f"/api/history/compare?a={a}&b={a}").status_code == 422


def test_bad_ids_rejected(client):
    assert client.get("/api/analysis/nope").status_code == 404
    assert client.get("/api/reports/DX-999999").status_code == 404
    assert client.post("/api/analysis/start", json={"repository_id": "../etc"}).status_code == 422
    assert client.post("/api/repositories/sample", json={"scenario_id": "nope-nope"}).status_code == 404


def test_upload_zip_plus_zip(client, tmp_path):
    base, head = tmp_path / "b", tmp_path / "h"
    copy_tree_filtered(config.SAMPLE_REPO_DIR, base)
    shutil.copytree(base, head)
    f = head / "payment-service" / "app" / "main.py"
    f.write_text(f.read_text().replace("payment_status", "status"))
    res = client.post("/api/repositories/upload", data={"name": "mine"},
                      files={"base_zip": ("b.zip", _zip_dir(base)), "head_zip": ("h.zip", _zip_dir(head))})
    assert res.status_code == 200, res.text
    info = res.json()
    assert "payment-service" in info["changed_services"]
    out = client.post("/api/analysis/start", json={"repository_id": info["repository_id"]}).json()
    assert out["risk"]["score"] > 0


def test_upload_zip_plus_diff_text(client, tmp_path):
    base = tmp_path / "b"
    copy_tree_filtered(config.SAMPLE_REPO_DIR, base)
    diff = (config.SAMPLE_REPO_DIR / "scenarios" / "scenario-2-non-breaking.diff").read_text()
    res = client.post("/api/repositories/upload", data={"diff_text": diff},
                      files={"base_zip": ("b.zip", _zip_dir(base))})
    assert res.status_code == 200, res.text
    assert res.json()["mode"] == "zip+diff"


def test_upload_validation(client, tmp_path):
    z = _zip_dir(tmp_path)  # empty zip
    assert client.post("/api/repositories/upload", files={"base_zip": ("b.zip", z)}).status_code == 422
    assert client.post("/api/repositories/upload", data={"diff_text": "garbage"}, files={"base_zip": ("b.zip", b"notzip")}).status_code == 400
