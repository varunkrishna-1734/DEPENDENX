from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import config
from ..db import RepositoryRow, get_session
from ..engines.dependency_engine import discover_services
from ..models.schemas import RepoInfo, SampleRequest
from ..utils.archive import ArchiveError, copy_tree_filtered, safe_extract_zip
from ..utils.diffing import PatchError, apply_patches, compute_diff, parse_unified_diff

router = APIRouter(prefix="/api", tags=["repositories"])


def repo_dir(repo_id: str) -> Path:
    return config.REPOS_DIR / repo_id


def _info(repo: RepositoryRow) -> RepoInfo:
    return RepoInfo(**repo.meta["info"], repository_id=repo.id, name=repo.name, mode=repo.mode)


def _finalise(session: Session, repo_id: str, name: str, mode: str, scenario: str | None, diff_text: str) -> RepoInfo:
    """Parse the diff, build the patched tree and persist the repository."""
    rd = repo_dir(repo_id)
    try:
        patches = parse_unified_diff(diff_text)
        if not patches:
            raise HTTPException(422, "The diff contains no file changes. Upload a unified diff (git diff output) or a changed ZIP.")
        if mode != "zip+zip":
            apply_patches(rd / "base", rd / "head", patches)
    except PatchError as exc:
        shutil.rmtree(rd, ignore_errors=True)
        raise HTTPException(422, str(exc)) from exc
    except HTTPException:
        shutil.rmtree(rd, ignore_errors=True)
        raise
    (rd / "changes.diff").write_text(diff_text, encoding="utf-8")
    services = discover_services(rd / "base")
    if not services:
        shutil.rmtree(rd, ignore_errors=True)
        raise HTTPException(422, "No microservices were found. Use one top-level folder per service (service.yaml, openapi.yaml, main.py or requirements.txt).")
    changed_files = []
    changed_services: set[str] = set()
    for fp in patches:
        parts = Path(fp.path).parts
        svc = parts[0] if len(parts) > 1 and parts[0] in services else None
        if svc:
            changed_services.add(svc)
        changed_files.append({"path": fp.path, "status": fp.status, "service": svc})
    info = {
        "services": [{"id": s.id, "name": s.name} for s in services.values()],
        "changed_files": changed_files,
        "changed_services": sorted(changed_services),
    }
    row = RepositoryRow(id=repo_id, name=name[:200], mode=mode, scenario=scenario, meta={"info": info})
    session.add(row)
    session.commit()
    return _info(row)


@router.get("/samples")
def list_samples() -> list[dict]:
    meta = config.SAMPLE_REPO_DIR / "scenarios" / "scenarios.json"
    if not meta.is_file():
        raise HTTPException(503, "Sample scenarios are not installed on this server.")
    return json.loads(meta.read_text(encoding="utf-8"))


@router.post("/repositories/sample", response_model=RepoInfo)
def create_sample(req: SampleRequest, session: Session = Depends(get_session)) -> RepoInfo:
    scenarios = {s["id"]: s for s in list_samples()}
    sc = scenarios.get(req.scenario_id)
    if sc is None:
        raise HTTPException(404, f"Unknown scenario '{req.scenario_id}'.")
    repo_id = f"repo_{uuid.uuid4().hex[:8]}"
    rd = repo_dir(repo_id)
    copy_tree_filtered(config.SAMPLE_REPO_DIR, rd / "base")
    diff_text = (config.SAMPLE_REPO_DIR / "scenarios" / f"{req.scenario_id}.diff").read_text(encoding="utf-8")
    return _finalise(session, repo_id, f"sample-ecommerce · {sc['title']}", "sample", req.scenario_id, diff_text)


async def _save_upload(upload: UploadFile, dest: Path, limit_bytes: int) -> int:
    size = 0
    with open(dest, "wb") as out:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > limit_bytes:
                raise HTTPException(413, f"'{upload.filename}' is larger than the {limit_bytes // (1024 * 1024)} MB limit.")
            out.write(chunk)
    return size


@router.post("/repositories/upload", response_model=RepoInfo)
async def upload_repository(
    name: str = Form(default=""),
    base_zip: UploadFile = File(...),
    head_zip: UploadFile | None = File(default=None),
    diff: UploadFile | None = File(default=None),
    diff_text: str = Form(default=""),
    session: Session = Depends(get_session),
) -> RepoInfo:
    if head_zip is None and diff is None and not diff_text.strip():
        raise HTTPException(422, "Provide either a changed ZIP (head_zip) or a Git diff (diff file or diff_text).")
    repo_id = f"repo_{uuid.uuid4().hex[:8]}"
    rd = repo_dir(repo_id)
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    text = ""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "base.zip"
            await _save_upload(base_zip, base_path, limit)
            safe_extract_zip(base_path, rd / "base")
            if head_zip is not None:
                head_path = Path(tmp) / "head.zip"
                await _save_upload(head_zip, head_path, limit)
                safe_extract_zip(head_path, rd / "head")
                text = compute_diff(rd / "base", rd / "head")
                mode = "zip+zip"
            else:
                if diff is not None:
                    raw = await diff.read(config.MAX_DIFF_KB * 1024 + 1)
                    if len(raw) > config.MAX_DIFF_KB * 1024:
                        raise HTTPException(413, f"The diff is larger than {config.MAX_DIFF_KB} KB.")
                    text = raw.decode("utf-8", errors="replace")
                else:
                    if len(diff_text.encode()) > config.MAX_DIFF_KB * 1024:
                        raise HTTPException(413, f"The diff is larger than {config.MAX_DIFF_KB} KB.")
                    text = diff_text
                mode = "zip+diff"
        nm = name.strip() or Path(base_zip.filename or "repository").stem
        return _finalise(session, repo_id, nm, mode, None, text)
    except ArchiveError as exc:
        shutil.rmtree(rd, ignore_errors=True)
        raise HTTPException(400, str(exc)) from exc
    except HTTPException:
        shutil.rmtree(rd, ignore_errors=True)
        raise
