"""Test Recommendation Engine – turns impact evidence into a prioritised list of tests to run before merging,
plus concrete remediation suggestions (before/after snippets) where the evidence allows."""
from __future__ import annotations

import re
from typing import Any

from .dependency_engine import DependencyModel, display_name
from .impact_engine import SEV_RANK

PRIO = {"P0": 0, "P1": 1, "P2": 2}


def _find_tests(model: DependencyModel, service: str, tokens: list[str]) -> tuple[str | None, list[dict]]:
    """First existing test file mentioning one of the tokens + the stale references it contains."""
    svc = model.services.get(service)
    if not svc:
        return None, []
    for rel in svc.test_files:
        lines = model.read(rel).split("\n")
        hits = [{"file": rel, "line": i, "snippet": l.strip()[:160]} for i, l in enumerate(lines, 1)
                for t in tokens if t and re.search(r"(?<![\w])" + re.escape(t) + r"(?![\w])", l)]
        if hits:
            return rel, hits
    return None, []


def _cmd(service: str, rel: str | None) -> str | None:
    if not rel:
        return None
    inner = rel.split("/", 1)[1] if "/" in rel else rel
    return f"cd {service} && pytest {inner}"


def recommend_tests(changes: list[dict], impact: dict[str, Any], head: DependencyModel) -> list[dict[str, Any]]:
    tests: dict[tuple, dict[str, Any]] = {}

    def add(service: str, level: str, title: str, desc: str, prio: str, reason: str, existing: str | None = None):
        key = (service, level, title)
        cur = tests.get(key)
        if cur and PRIO[cur["priority"]] <= PRIO[prio]:
            return
        tests[key] = {"service": service, "level": level, "title": title, "description": desc, "priority": prio,
                      "existing_test": existing, "command": _cmd(service, existing), "reason": reason}

    for ch in changes:
        if ch["scope_type"] == "internal" or not ch["service"]:
            continue
        src, sev = ch["service"], ch["severity"]
        sname = display_name(src)
        base_prio = {"breaking": "P0", "potentially_breaking": "P1"}.get(sev, "P2")
        old, new, scope = ch.get("field_old"), ch.get("field_new"), ch["scope"]
        label = scope.replace("topic:", "`").replace("table:", "`") + ("`" if scope.startswith(("topic:", "table:")) else "")
        tokens = [t for t in (old, new, ch.get("table")) if t]
        if ch["scope_type"] == "http":
            tokens.append("/" + scope.split(" ", 1)[1].strip("/").split("/")[0])
        existing, hits = _find_tests(head, src, tokens)

        # ---- provider side
        if ch["scope_type"] == "http":
            expect = f"returns `{new}` and no longer returns `{old}`" if old and new else (f"no longer exposes `{old}`" if old else f"exposes `{new}`" if new else "keeps its contract")
            add(src, "unit", f"{sname} API unit test – {scope}", f"Assert that {scope} {expect}.", base_prio, ch["title"], existing)
            add(src, "contract", f"{sname} provider contract test – {scope}", f"Validate the response/request schema of {scope} against the OpenAPI spec.", base_prio, ch["title"])
        elif ch["scope_type"] == "event":
            add(src, "unit", f"{sname} event payload unit test – {label}", f"Assert the published `{scope.split(':', 1)[1]}` payload fields.", base_prio, ch["title"], existing)
            add(src, "contract", f"{sname} event contract test – {label}", "Pin the event schema so subscribers can verify it.", base_prio, ch["title"])
        elif ch["scope_type"] == "db":
            add(src, "schema", f"{sname} migration test – {label}", "Apply the migration to a copy of production data and run the service's queries.", base_prio, ch["title"], existing)
        elif ch["scope_type"] == "config":
            add(src, "integration", f"{sname} startup/config smoke test", f"Start the service with the new `{ch.get('config_key')}` and call its health endpoint.", base_prio, ch["title"])

        # ---- stale tests in the provider that still assert removed things
        if old and old != new and sev in {"breaking", "potentially_breaking"} and hits and ch["scope_type"] != "db":
            h = hits[0]
            add(src, "unit", f"Update stale test {h['file']}:{h['line']}", f"This existing test still references `{old}`: {h['snippet']}", "P0",
                "A removed/renamed field is still asserted by the provider's own tests.", h["file"])

        # ---- consumers
        for a in impact["per_change"].get(ch["id"], []):
            cname = display_name(a.consumer)
            c_exist = (head.services[a.consumer].test_files[:1] or [None])[0] if a.consumer in head.services else None
            if a.status == "UNLIKELY":
                if sev in {"breaking", "potentially_breaking"} and a.contract:
                    add(a.consumer, "integration", f"{cname} → {sname} smoke test", f"Quick regression run of the {cname}/{sname} interaction.", "P2",
                        f"{cname} depends on {sname} but no use of the changed element was found.", c_exist)
                continue
            prio = "P0" if (a.status == "CONFIRMED" and sev == "breaking") else "P1"
            if ch["scope_type"] == "http":
                add(a.consumer, "integration", f"{cname} → {sname} integration test ({scope})", f"Call {scope} from {cname} end-to-end and verify it still parses the response.", prio, a.reason, c_exist)
                add(a.consumer, "contract", f"{cname} consumer contract test – {scope}", f"Record what {cname} reads from {scope} and verify the provider still delivers it.", prio, a.reason)
            elif ch["scope_type"] == "event":
                add(a.consumer, "contract", f"{cname} event contract test – {label}", f"Feed the new `{scope.split(':', 1)[1]}` payload to {cname}'s handler and assert it processes it.", prio, a.reason, c_exist)
                add(a.consumer, "integration", f"{sname} → {cname} event integration test", f"Publish the event from {sname} and verify {cname} reacts correctly.", prio, a.reason)
            elif ch["scope_type"] == "db":
                add(a.consumer, "schema", f"Schema compatibility test: {cname} queries on {label}", f"Run every SQL statement of {cname} that touches {label} against the migrated schema.", prio, a.reason, c_exist)
            else:
                add(a.consumer, "integration", f"{cname} → {sname} connectivity test", f"Verify {cname} can still reach {sname} after the configuration change.", prio, a.reason, c_exist)

    # ---- indirect services
    for sid, d in impact["services"].items():
        if d["impact"] == "INDIRECT" and d["confidence"] in {"CONFIRMED", "POSSIBLE"}:
            chain = " → ".join(display_name(x) for x in d["via"])
            first = (head.services[sid].test_files[:1] or [None])[0] if sid in head.services else None
            add(sid, "integration", f"End-to-end flow test: {chain}", "Exercise the whole call chain so a propagated failure is caught.", "P1", d["reason"], first)

    out = sorted(tests.values(), key=lambda t: (PRIO[t["priority"]], t["service"], t["level"], t["title"]))
    for i, t in enumerate(out, 1):
        t["id"] = f"T-{i}"
    return out


def _swap_quoted(line: str, old: str, new: str) -> str:
    return re.sub(r"""(['"])""" + re.escape(old) + r"""\1""", lambda m: f"{m.group(1)}{new}{m.group(1)}", line)


def build_remediation(changes: list[dict], impact: dict[str, Any], head: DependencyModel) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ch in changes:
        if ch["scope_type"] == "internal" or ch["severity"] not in {"breaking", "potentially_breaking"}:
            continue
        old, new = ch.get("field_old"), ch.get("field_new")
        src = ch["service"]
        # provider-side: keep an alias for one release
        if ch["kind"] in {"response_field_renamed", "event_field_renamed"} and old and new:
            out.append({
                "service": display_name(src), "title": f"Keep a deprecated alias for `{old}` for one release",
                "file": ch["file"], "before": None,
                "after": f'"{new}": value,\n"{old}": value,  # deprecated – remove once all consumers read "{new}"',
                "note": "Publishing both names lets consumers migrate independently and removes the need for a lock-step deploy.",
            })
        elif ch["kind"] == "column_renamed" and old and new:
            out.append({
                "service": display_name(src), "title": f"Bridge the renamed column `{ch.get('table')}.{old}`",
                "file": ch["file"], "before": None,
                "after": f"CREATE VIEW {ch.get('table')}_compat AS SELECT *, {new} AS {old} FROM {ch.get('table')};",
                "note": "Or keep the old column until every direct reader has migrated (expand → migrate → contract).",
            })
        # consumer-side: concrete edits at the evidence line
        for a in impact["per_change"].get(ch["id"], []):
            if a.status not in {"CONFIRMED", "POSSIBLE"} or not a.evidence:
                continue
            ev = a.evidence[0]
            before = ev["snippet"]
            after = None
            if new and old and new != old:
                after = _swap_quoted(before, old, new)
                if after == before:
                    after = re.sub(r"(?<![\w])" + re.escape(old) + r"(?![\w])", new, before)
                if after == before:
                    after = None
            if ch["kind"] == "endpoint_path_changed" and ch.get("new"):
                after = f"# call {ch['new']} instead of {ch['old']}"
            note = (f"Update the reference at {ev['file']}:{ev['line']}. " if after else "") + \
                   (f"During rollout read both names, e.g. `data.get(\"{new}\", data.get(\"{old}\"))`." if ch["scope_type"] in {"http", "event"} and new and old else "Verify with the recommended tests.")
            out.append({"service": display_name(a.consumer), "title": f"Update {display_name(a.consumer)} for: {ch['title']}",
                        "file": f"{ev['file']}:{ev['line']}", "before": before, "after": after, "note": note})
    seen, uniq = set(), []
    for r in out:
        k = (r["service"], r["title"], r["file"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq
