import shutil
import subprocess
from pathlib import Path

import pytest

from app import config
from app.utils.archive import copy_tree_filtered
from app.utils.diffing import PatchError, apply_patches, compute_diff, parse_unified_diff


def _same(a: Path, b: Path):
    fa = {p.relative_to(a): p.read_bytes() for p in a.rglob("*") if p.is_file()}
    fb = {p.relative_to(b): p.read_bytes() for p in b.rglob("*") if p.is_file()}
    assert fa == fb


def test_roundtrip_modify_add_delete(tmp_path):
    base, head, out = tmp_path / "base", tmp_path / "head", tmp_path / "out"
    copy_tree_filtered(config.SAMPLE_REPO_DIR, base)
    shutil.copytree(base, head)
    f = head / "payment-service" / "app" / "main.py"
    f.write_text(f.read_text().replace("payment_status", "status"))
    (head / "order-service" / "new_file.py").write_text("X = 1\n")
    (head / "notification-service" / "app" / "events.py").unlink()
    patches = parse_unified_diff(compute_diff(base, head))
    assert {p.status for p in patches} >= {"modified", "added", "deleted"}
    apply_patches(base, out, patches)
    _same(head, out)


def test_parses_real_git_diff(tmp_path):
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, text=True, check=True)
    run("init", "-q")
    run("config", "user.email", "t@t"); run("config", "user.name", "t")
    (tmp_path / "s.py").write_text("a = 1\nb = 2\n")
    run("add", "."); run("commit", "-qm", "x")
    (tmp_path / "s.py").write_text("a = 1\nb = 3\nc = 4\n")
    patches = parse_unified_diff(run("diff").stdout)
    assert [p.path for p in patches] == ["s.py"]
    assert patches[0].additions == 2 and patches[0].deletions == 1


def test_context_mismatch_rejected(tmp_path):
    base = tmp_path / "base"; base.mkdir()
    (base / "x.py").write_text("one\ntwo\n")
    bad = "--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n one\n-NOPE\n+three\n"
    with pytest.raises(PatchError):
        apply_patches(base, tmp_path / "head", parse_unified_diff(bad))


def test_path_traversal_rejected(tmp_path):
    base = tmp_path / "base"; base.mkdir()
    evil = "--- /dev/null\n+++ b/../../evil.py\n@@ -0,0 +1 @@\n+x = 1\n"
    with pytest.raises(PatchError):
        apply_patches(base, tmp_path / "head", parse_unified_diff(evil))
