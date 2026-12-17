"""Risk Assessment Engine – an explainable 0-100 score built from five visible factors.

The weights are prototype defaults (30/20/20/15/15), not statistically validated failure probabilities.
Cross-service factors only apply to *external* (contract) changes; internal-only edits score 0.
"""
from __future__ import annotations

import re
from typing import Any

from .dependency_engine import DependencyModel
from .impact_engine import RANK, SEV_RANK

SCHEMA_PREFIXES = ("response_field", "event_field", "request_field", "request_param", "column_", "table_")
NOTE = ("Prototype weights – an explainable heuristic, not a statistically validated probability of failure. "
        "Calibrate them against your own incident history.")


def level_for(score: int) -> str:
    return "HIGH" if score >= 60 else "MEDIUM" if score >= 30 else "LOW"


def _tokens(changes: list[dict]) -> set[str]:
    toks: set[str] = set()
    for c in changes:
        for k in ("field_old", "field_new", "table", "column"):
            v = c.get(k)
            if v and len(str(v)) >= 3 and " " not in str(v):
                toks.add(str(v))
        scope = c["scope"]
        if c["scope_type"] == "http":
            path = scope.split(" ", 1)[1]
            seg = [p for p in path.split("/") if p and p != "{}"]
            if seg:
                toks.add("/" + seg[0])
        elif c["scope_type"] == "event":
            toks.add(scope.split(":", 1)[1])
    return toks


def coverage_gap(model: DependencyModel, service: str, tokens: set[str]) -> float:
    """Fraction of 'missing' coverage: 1.0 no tests, 0.5 tests that never mention the change, 0.0 tests that do."""
    svc = model.services.get(service)
    if not svc or not svc.test_files:
        return 1.0
    text = "\n".join(model.read(f) for f in svc.test_files)
    return 0.0 if any(re.search(r"(?<![\w])" + re.escape(t), text) for t in tokens) else 0.5


def assess_risk(changes: list[dict], impact: dict[str, Any], head: DependencyModel, base: DependencyModel) -> dict[str, Any]:
    ext = [c for c in changes if c["severity"] != "internal"]
    info = impact["services"]
    factors: list[dict[str, Any]] = []
    sev = max((SEV_RANK[c["severity"]] for c in ext), default=0)

    # 1. breaking API change (30)
    if sev >= 3:
        n = sum(1 for c in ext if c["severity"] == "breaking")
        pts, ex = 30, f"{n} breaking contract change(s) detected (renamed/removed field, endpoint, event or column)."
    elif sev == 2:
        pts, ex = 15, "Potentially breaking change(s): signatures, configuration or constraints changed."
    else:
        pts, ex = 0, "No breaking contract change – only additive or internal edits." if ext or changes else "No changes detected."
    factors.append({"key": "breaking", "label": "Breaking API change", "weight": 30, "points": pts, "explanation": ex})

    affected = [s for s in info.values() if s["impact"] in {"DIRECT", "INDIRECT"} and s["confidence"] in {"CONFIRMED", "POSSIBLE"}]
    confirmed = [s for s in affected if s["confidence"] == "CONFIRMED"]

    # 2. number of affected dependents (20)
    if sev >= 2 and affected:
        pts = min(20, 8 + 6 * (len(affected) - 1))
        if not confirmed:
            pts = round(pts * 0.6)
        ex = f"{len(affected)} dependent service(s) affected ({len(confirmed)} confirmed, {len(affected) - len(confirmed)} possible)."
    else:
        pts, ex = 0, "No dependent service is affected by a breaking change." if sev >= 2 else "Not applicable – the change is not breaking."
    factors.append({"key": "dependents", "label": "Number of affected dependents", "weight": 20, "points": pts, "explanation": ex})

    # 3. schema incompatibility (20)
    schema_changes = [c for c in ext if c["kind"].startswith(SCHEMA_PREFIXES) and SEV_RANK[c["severity"]] >= 2]
    if schema_changes:
        statuses = [a.status for c in schema_changes for a in impact["per_change"].get(c["id"], [])]
        best = max((RANK[s] for s in statuses), default=0)
        if best == 3:
            pts, ex = 20, "A schema/field change is referenced by at least one consumer (confirmed incompatibility)."
        elif best == 2:
            pts, ex = 10, "A schema/field change may be used by a consumer (possible incompatibility)."
        else:
            pts, ex = 5, "Schema/field change detected, but no consumer was found using it."
    else:
        pts, ex = 0, "No incompatible schema change."
    factors.append({"key": "schema", "label": "Schema incompatibility", "weight": 20, "points": pts, "explanation": ex})

    # 4. critical service dependency (15)
    pts, ex = 0, "The changed service is not marked critical and has few dependents."
    if sev >= 2:
        for sid in impact["sources"]:
            svc = head.services.get(sid) or base.services.get(sid)
            fan_in = len({c for (c, p) in base.edges if p == sid})
            if svc and svc.critical:
                pts, ex = 15, f"{svc.name} is marked critical in service.yaml."
                break
            if fan_in >= 2 and pts < 8:
                pts, ex = 8, f"{svc.name if svc else sid} has {fan_in} dependent services (high fan-in)."
    factors.append({"key": "critical", "label": "Critical service dependency", "weight": 15, "points": pts, "explanation": ex})

    # 5. missing tests (15)
    if sev >= 2:
        toks = _tokens(ext)
        considered = sorted(set(impact["sources"]) | {s["id"] for s in affected})
        miss = {sid: coverage_gap(head, sid, toks) for sid in considered}
        avg = sum(miss.values()) / len(miss) if miss else 0
        pts = round(15 * avg)
        no_tests = [sid for sid, m in miss.items() if m == 1.0]
        ex = (f"No tests at all in: {', '.join(no_tests)}. " if no_tests else "") + \
             f"Average missing-coverage {avg:.0%} across {len(miss)} service(s) (tests that never mention the change count as 50%)."
    else:
        pts, ex = 0, "Not applicable – the change is not breaking."
    factors.append({"key": "tests", "label": "Missing tests", "weight": 15, "points": pts, "explanation": ex})

    score = max(0, min(100, sum(f["points"] for f in factors)))
    return {"score": score, "level": level_for(score), "factors": factors, "note": NOTE}
