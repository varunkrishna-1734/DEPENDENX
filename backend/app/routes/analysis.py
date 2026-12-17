from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import AnalysisRow, RepositoryRow, get_session, next_analysis_id, valid_analysis_id
from ..engines.pipeline import AnalysisError, run_analysis
from ..models.schemas import StartRequest
from ..utils.diffing import PatchError, parse_unified_diff
from .repository import repo_dir

router = APIRouter(prefix="/api", tags=["analysis"])


def load_analysis(session: Session, analysis_id: str) -> AnalysisRow:
    if not valid_analysis_id(analysis_id):
        raise HTTPException(404, "Analysis not found.")
    row = session.get(AnalysisRow, analysis_id)
    if row is None:
        raise HTTPException(404, "Analysis not found.")
    return row


@router.post("/analysis/start")
def start_analysis(req: StartRequest, session: Session = Depends(get_session)) -> dict:
    repo = session.get(RepositoryRow, req.repository_id)
    if repo is None:
        raise HTTPException(404, "Repository not found. Upload it again.")
    rd = repo_dir(repo.id)
    if not (rd / "changes.diff").is_file():
        raise HTTPException(410, "The stored repository files are no longer available. Upload it again.")
    try:
        patches = parse_unified_diff((rd / "changes.diff").read_text(encoding="utf-8"))
        result = run_analysis(rd / "base", rd / "head", patches, req.source_service or None)
    except (AnalysisError, PatchError) as exc:
        raise HTTPException(422, str(exc)) from exc
    seq, aid = next_analysis_id(session)
    now = datetime.now(timezone.utc)
    result.update(
        analysis_id=aid, created_at=now.isoformat(timespec="seconds"),
        repository={"id": repo.id, "name": repo.name, "mode": repo.mode, "scenario": repo.scenario},
    )
    session.add(AnalysisRow(
        id=aid, seq=seq, repository_id=repo.id, created_at=now, risk_score=result["risk"]["score"],
        risk_level=result["risk_level"], changed_services=result["changed_services"], result=result,
    ))
    session.commit()
    return result


@router.get("/analysis/latest")
def latest_analysis(session: Session = Depends(get_session)) -> dict:
    row = session.execute(select(AnalysisRow).order_by(AnalysisRow.seq.desc()).limit(1)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "No analyses yet.")
    return row.result


@router.get("/analysis/{analysis_id}")
def get_analysis(analysis_id: str, session: Session = Depends(get_session)) -> dict:
    return load_analysis(session, analysis_id).result


@router.get("/dependencies/{analysis_id}")
def get_dependencies(analysis_id: str, session: Session = Depends(get_session)) -> dict:
    return load_analysis(session, analysis_id).result["dependency_graph"]


@router.get("/impact/{analysis_id}")
def get_impact(analysis_id: str, session: Session = Depends(get_session)) -> dict:
    r = load_analysis(session, analysis_id).result
    return {"analysis_id": analysis_id, "changed_service": r["changed_service"], "risk_level": r["risk_level"],
            "affected_services": r["affected_services"], "recommendations": r["recommendations"]}
