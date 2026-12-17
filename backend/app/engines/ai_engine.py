"""AI Explanation Engine.

Design rule from the blueprint: *the AI must not invent dependencies*. So the explanation is built in two layers:

1. A deterministic, evidence-only explanation (always produced – works offline, no API key).
2. Optionally, Gemini rewrites the prose from a structured evidence bundle. Its answer is validated against the
   known service ids and discarded if it mentions anything that the analysis did not find.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .. import config
from .dependency_engine import display_name

FAILURE_BY_KIND = {
    "field": "KeyError / missing value when parsing the payload – the handler or request fails.",
    "endpoint": "HTTP 404 Not Found from the removed or moved endpoint.",
    "event": "Subscriber never receives the event, so downstream work silently stops.",
    "db": "SQL error (no such column / table) – queries fail at runtime.",
    "config": "Service cannot be reached or configured as before.",
    "request": "HTTP 422/400 validation errors for callers that do not send the new shape.",
}


def _kind_bucket(ch: dict) -> str:
    k = ch["kind"]
    if ch["scope_type"] == "db":
        return "db"
    if k.startswith("request"):
        return "request"
    if k.startswith(("endpoint",)):
        return "endpoint"
    if k.startswith("event_removed"):
        return "event"
    if ch["scope_type"] == "config":
        return "config"
    return "field"


def evidence_bundle(result: dict[str, Any], changes: list[dict], impact: dict[str, Any]) -> dict[str, Any]:
    svcs = impact["services"]
    return {
        "changed_services": [display_name(s) for s in impact["sources"]],
        "changes": [
            {"id": c["id"], "service": c["service"], "type": c["kind"], "severity": c["severity"], "scope": c["scope"],
             "old": c.get("old"), "new": c.get("new"), "file": c["file"]}
            for c in changes if c["scope_type"] != "internal"
        ],
        "affected_services": [
            {"id": s["id"], "name": s["name"], "impact": s["impact"], "status": s["confidence"], "reason": s["reason"],
             "evidence": [f"{e['file']}:{e['line']} {e['snippet']}" for e in s["evidence"][:3]]}
            for s in svcs.values() if s["impact"] in {"DIRECT", "INDIRECT"}
        ],
        "risk": {"score": result["risk"]["score"], "level": result["risk"]["level"]},
        "service_ids": sorted(svcs),
    }


def rule_based(changes: list[dict], impact: dict[str, Any], risk: dict[str, Any], tests: list[dict]) -> dict[str, Any]:
    svcs = impact["services"]
    ext = [c for c in changes if c["scope_type"] != "internal"]
    confirmed = [s for s in svcs.values() if s["impact"] in {"DIRECT", "INDIRECT"} and s["confidence"] == "CONFIRMED"]
    possible = [s for s in svcs.values() if s["impact"] in {"DIRECT", "INDIRECT"} and s["confidence"] == "POSSIBLE"]
    unlikely = [s for s in svcs.values() if s["impact"] == "DIRECT" and s["confidence"] == "UNLIKELY"]
    names = lambda lst: ", ".join(s["name"] for s in lst)  # noqa: E731

    if not changes:
        summary = "No changes were detected in the supported file types (Python, OpenAPI, SQL, configuration)."
    elif not ext:
        summary = "Only internal edits were detected (function bodies / signatures). No cross-service contract changed, so no other service can be affected through its contracts."
    else:
        top = [c for c in ext if c["severity"] in {"breaking", "potentially_breaking"}] or ext
        confirmed_count = lambda c: sum(1 for a in impact["per_change"].get(c["id"], []) if a.status == "CONFIRMED")  # noqa: E731
        head = max(top, key=lambda c: (confirmed_count(c), -top.index(c)))
        what = {
            "response_field_renamed": f"The response field `{head.get('field_old')}` of {head['scope']} was renamed to `{head.get('field_new')}`",
            "event_field_renamed": f"The event field `{head.get('field_old')}` of `{head['scope']}` was renamed to `{head.get('field_new')}`",
            "column_renamed": f"The database column `{head.get('table')}.{head.get('field_old')}` was renamed to `{head.get('field_new')}`",
        }.get(head["kind"], head["title"].rstrip("."))
        more = f" (plus {len(top) - 1} related change(s))" if len(top) > 1 else ""
        if confirmed:
            tail = f" {names(confirmed)} still reference{'s' if len(confirmed) == 1 else ''} the old contract and will likely break."
        elif possible:
            tail = f" {names(possible)} may be affected."
        elif head["severity"] == "non_breaking":
            tail = " The change is additive; existing consumers remain compatible."
        else:
            tail = " No consumer was found using the changed element."
        summary = what + more + "." + tail

    parts = []
    for s in confirmed + possible:
        parts.append(f"{s['name']} ({s['impact'].lower()}, {s['confidence'].lower()}): {s['reason']}")
    if unlikely:
        parts.append(f"{names(unlikely)} depend{'s' if len(unlikely) == 1 else ''} on the changed service but no use of the changed element was found – a dependency alone is not a failure.")
    if not parts:
        parts.append("No other service uses the changed element." if ext else "Nothing outside the changed service is affected.")
    impact_expl = " ".join(parts) + f" Overall risk: {risk['level']} ({risk['score']}/100)."

    evidence: list[str] = []
    for s in confirmed + possible:
        for e in s["evidence"][:2]:
            evidence.append(f"{s['name']} · {e['file']}:{e['line']} → {e['snippet']}")
    failures: list[str] = []
    for s in confirmed + possible:
        for cid in s["caused_by"]:
            ch = next((c for c in changes if c["id"] == cid), None)
            if ch and ch["severity"] != "non_breaking":
                msg = f"{s['name']}: {FAILURE_BY_KIND[_kind_bucket(ch)]}"
                if msg not in failures:
                    failures.append(msg)
    remediation: list[str] = []
    p0 = [t for t in tests if t["priority"] == "P0"]
    if p0:
        remediation.append(f"Run the {len(p0)} P0 test(s) listed below before merging.")
    for s in confirmed:
        e = s["evidence"][0] if s["evidence"] else None
        if e:
            remediation.append(f"Update {s['name']} at {e['file']}:{e['line']} to use the new contract.")
    if any(c["kind"].endswith("renamed") for c in ext):
        remediation.append("Publish both the old and new names for one release, then remove the old one once consumers have migrated.")
    if ext and not confirmed and not possible:
        remediation.append("Add a consumer contract test so future changes to this contract are caught automatically.")
    remediation.append("Re-run DependenX after fixing to confirm the impact has cleared.")
    return {
        "summary": summary, "impact_explanation": impact_expl, "evidence": evidence[:8],
        "potential_failures": failures, "suggested_remediation": remediation, "generated_by": "rule-based engine",
    }


_SVC_ID = re.compile(r"\b[a-z0-9]+(?:-[a-z0-9]+)*-service\b")


def _gemini(bundle: dict[str, Any]) -> dict[str, Any] | None:
    if not config.GEMINI_API_KEY:
        return None
    prompt = (
        "You are the explanation layer of DependenX, a microservice change-impact tool. Using ONLY the JSON evidence below, "
        "write a concise explanation for developers. Do not mention any service, file, field or dependency that is not in the "
        "evidence. Distinguish confirmed breakages from possible ones. Respond as JSON with keys: summary (string, 1-2 sentences), "
        "impact_explanation (string, one short paragraph), potential_failures (array of strings), suggested_remediation (array of strings).\n\n"
        + json.dumps(bundle)
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": config.GEMINI_API_KEY})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https endpoint
            data = json.loads(resp.read())
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        out = json.loads(text)
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError, OSError):
        return None
    if not isinstance(out, dict) or not all(isinstance(out.get(k), str) for k in ("summary", "impact_explanation")):
        return None
    for k in ("potential_failures", "suggested_remediation"):
        if not isinstance(out.get(k), list) or not all(isinstance(x, str) for x in out[k]):
            return None
    known = set(bundle["service_ids"])
    mentioned = set(_SVC_ID.findall(" ".join([out["summary"], out["impact_explanation"], *out["potential_failures"], *out["suggested_remediation"]])))
    if mentioned - known:  # the model invented a service → reject
        return None
    return out


def explain(result_partial: dict[str, Any], changes: list[dict], impact: dict[str, Any], risk: dict[str, Any], tests: list[dict]) -> dict[str, Any]:
    base = rule_based(changes, impact, risk, tests)
    ext = [c for c in changes if c["scope_type"] != "internal"]
    if not ext:
        return base
    bundle = evidence_bundle({"risk": risk}, changes, impact)
    llm = _gemini(bundle)
    if llm:
        base.update(
            summary=llm["summary"], impact_explanation=llm["impact_explanation"],
            potential_failures=llm["potential_failures"] or base["potential_failures"],
            suggested_remediation=llm["suggested_remediation"] or base["suggested_remediation"],
            generated_by=f"Gemini ({config.GEMINI_MODEL}), grounded on engine evidence",
        )
    return base
