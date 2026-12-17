"""Orchestrates the eight-stage DependenX pipeline for one (base tree, patches) pair."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..utils.diffing import FilePatch
from . import ai_engine
from .change_detector import detect_changes
from .dependency_engine import build_graph, display_name
from .impact_engine import RANK, SEV_RANK, ImpactAnalyzer
from .risk_engine import assess_risk
from .test_engine import build_remediation, recommend_tests


class AnalysisError(ValueError):
    pass


def run_analysis(base_dir: Path, head_dir: Path, patches: list[FilePatch], source_service: str | None = None) -> dict[str, Any]:
    # 1-2. discover services + dependencies on both versions of the repository
    base = build_graph(base_dir)
    head = build_graph(head_dir)
    all_ids = set(base.services) | set(head.services)
    if not all_ids:
        raise AnalysisError("No microservices were found. Put each service in its own top-level folder (with service.yaml, openapi.yaml, main.py or requirements.txt).")

    # 3. change detection
    cs = detect_changes(base_dir, head_dir, patches, all_ids)
    changes = cs.changes
    if source_service:
        if source_service not in all_ids:
            raise AnalysisError(f"Unknown source service '{source_service}'.")
        changes = [c for c in changes if c["service"] == source_service]
        if not changes:
            raise AnalysisError(f"The diff contains no analysable changes in '{source_service}'.")
        for i, c in enumerate(changes, 1):
            c["id"] = f"CH-{i}"

    # 4. impact analysis
    impact = ImpactAnalyzer(base, head, changes).run()
    # 5. risk
    risk = assess_risk(changes, impact, head, base)
    # 6-7. tests, remediation, explanation
    tests = recommend_tests(changes, impact, head)
    remediation = build_remediation(changes, impact, head)
    explanation = ai_engine.explain({}, changes, impact, risk, tests)

    svc_rows = []
    order = {"SOURCE": 0, "DIRECT": 1, "INDIRECT": 2, "NONE": 3}
    for d in impact["services"].values():
        svc_rows.append(dict(d))
    svc_rows.sort(key=lambda d: (order[d["impact"]], -RANK[d["confidence"]], d["name"]))
    affected = [d for d in svc_rows if d["impact"] in {"DIRECT", "INDIRECT"} and d["confidence"] in {"CONFIRMED", "POSSIBLE"}]

    sources = impact["sources"]
    primary = None
    if sources:
        primary = max(sources, key=lambda s: max(SEV_RANK[c["severity"]] for c in changes if c["service"] == s))
    for d in svc_rows:  # the changed service shows the overall level
        if d["impact"] == "SOURCE":
            d["risk_level"] = risk["level"]
    for n in impact["graph"]["nodes"]:
        if n["impact"] == "SOURCE":
            n["risk_level"] = risk["level"]

    count = lambda sev: sum(1 for c in changes if c["severity"] == sev)  # noqa: E731
    recs: list[str] = []
    for t in tests:
        if t["priority"] in {"P0", "P1"} and t["title"] not in recs:
            recs.append(t["title"])
    return {
        "changed_service": display_name(primary) if primary else None,
        "changed_services": sources,
        "risk_level": risk["level"],
        "summary": {
            "services_total": len(all_ids), "files_changed": len(cs.files), "changes_total": len(changes),
            "breaking": count("breaking"), "potentially_breaking": count("potentially_breaking"),
            "non_breaking": count("non_breaking"), "internal": count("internal"),
            "affected_total": len(affected), "direct": sum(1 for d in affected if d["impact"] == "DIRECT"),
            "indirect": sum(1 for d in affected if d["impact"] == "INDIRECT"),
        },
        "risk": risk,
        "changes": changes,
        "files": cs.files,
        "services": svc_rows,
        "affected_services": affected,
        "dependency_graph": impact["graph"],
        "tests": tests,
        "remediation": remediation,
        "explanation": explanation,
        "recommendations": recs[:8],
        "notes": cs.notes + head.warnings,
    }
