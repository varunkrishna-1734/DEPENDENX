from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import AnalysisRow, get_session
from .analysis import load_analysis

router = APIRouter(prefix="/api", tags=["history"])


def _item(row: AnalysisRow) -> dict:
    r = row.result
    return {
        "analysis_id": row.id, "created_at": row.created_at.isoformat() if row.created_at else r["created_at"],
        "repository": r["repository"]["name"], "scenario": r["repository"].get("scenario"),
        "changed_services": row.changed_services, "risk_level": row.risk_level, "risk_score": row.risk_score,
        "changes_total": r["summary"]["changes_total"], "affected_total": r["summary"]["affected_total"],
    }


@router.get("/history")
def history(session: Session = Depends(get_session)) -> list[dict]:
    rows = session.execute(select(AnalysisRow).order_by(AnalysisRow.seq.desc()).limit(200)).scalars().all()
    return [_item(r) for r in rows]


@router.get("/dashboard")
def dashboard(session: Session = Depends(get_session)) -> dict:
    counts = dict(session.execute(select(AnalysisRow.risk_level, func.count()).group_by(AnalysisRow.risk_level)).all())
    rows = session.execute(select(AnalysisRow).order_by(AnalysisRow.seq.desc()).limit(5)).scalars().all()
    latest = None
    if rows:
        r = rows[0].result
        latest = {
            "analysis_id": r["analysis_id"], "created_at": r["created_at"], "risk_level": r["risk_level"], "risk_score": r["risk"]["score"],
            "services_total": r["summary"]["services_total"], "changes_total": r["summary"]["changes_total"],
            "affected_total": r["summary"]["affected_total"], "breaking": r["summary"]["breaking"],
            "changed_services": r["changed_services"], "graph": r["dependency_graph"],
        }
    return {
        "totals": {"analyses": sum(counts.values()), "high_risk": counts.get("HIGH", 0), "medium_risk": counts.get("MEDIUM", 0), "low_risk": counts.get("LOW", 0)},
        "latest": latest, "recent": [_item(x) for x in rows],
    }


def _state(d: dict) -> str:
    if d["impact"] == "SOURCE":
        return "Changed"
    if d["impact"] == "NONE":
        return "No impact"
    return f"{d['impact'].title()} · {d['confidence'].title()}"


@router.get("/history/compare")
def compare(a: str, b: str, session: Session = Depends(get_session)) -> dict:
    ra, rb = load_analysis(session, a), load_analysis(session, b)
    if ra.id == rb.id:
        raise HTTPException(422, "Pick two different analyses.")
    A, B = ra.result, rb.result
    sa = {s["id"]: s for s in A["services"]}
    sb = {s["id"]: s for s in B["services"]}
    services = []
    for sid in sorted(set(sa) | set(sb)):
        x, y = sa.get(sid), sb.get(sid)
        xs, ys = (_state(x) if x else "—"), (_state(y) if y else "—")
        services.append({"id": sid, "name": (x or y)["name"], "a": xs, "b": ys, "changed": xs != ys})
    ta, tb = {c["title"] for c in A["changes"]}, {c["title"] for c in B["changes"]}
    return {
        "a": _item(ra), "b": _item(rb), "score_delta": rb.risk_score - ra.risk_score, "level_changed": ra.risk_level != rb.risk_level,
        "services": services, "changes_only_in_a": sorted(ta - tb), "changes_only_in_b": sorted(tb - ta),
    }
