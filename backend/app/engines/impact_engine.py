"""Impact Analysis Engine.

Dependency discovery says *who could be affected*; this engine decides *who actually uses the thing that changed*.

For every change it:
  1. finds the consumers of the changed contract in the BASE graph (who depended on the old behaviour),
  2. inspects the consumer's HEAD source for evidence (field names, SQL columns, call sites),
  3. grades each consumer  CONFIRMED / POSSIBLE / UNLIKELY,
  4. propagates CONFIRMED/POSSIBLE impact through the reverse dependency graph (NetworkX) to find INDIRECT impact.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from ..utils.pyparse import safe_parse, string_constants
from .dependency_engine import SQL_WORD, DependencyModel, Edge, display_name, snippet

RANK = {"CONFIRMED": 3, "POSSIBLE": 2, "UNLIKELY": 1, "NONE": 0}
SEV_RANK = {"breaking": 3, "potentially_breaking": 2, "non_breaking": 1, "internal": 0}
FIELD_REMOVING = {
    "response_field_renamed", "response_field_removed", "response_field_type_changed",
    "event_field_renamed", "event_field_removed", "event_field_type_changed",
}
ADDITIVE = {"response_field_added", "event_field_added", "endpoint_added", "event_added", "table_added", "column_added",
            "request_field_added"}
STRICT_SCHEMA = re.compile(r"""extra\s*=\s*['"]forbid['"]|additionalProperties\s*:\s*false|forbid_extra|strict\s*=\s*True""", re.I)


@dataclass
class Assessment:
    consumer: str
    status: str
    reason: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    contract: str | None = None


def _word(token: str) -> re.Pattern:
    return re.compile(r"(?<![\w])" + re.escape(token) + r"(?![\w])")


def _refs(model: DependencyModel, files: list[str], token: str, limit: int = 5) -> list[dict[str, Any]]:
    rx = _word(token)
    out = []
    for rel in files:
        for i, line in enumerate(model.read(rel).split("\n"), 1):
            if line.strip().startswith(("#", "//", "--")):
                continue
            if rx.search(line):
                out.append({"file": rel, "line": i, "snippet": line.strip()[:200]})
                if len(out) >= limit:
                    return out
    return out


def _sql_refs(model: DependencyModel, files: list[str], table: str, column: str | None) -> tuple[list[dict], bool]:
    """(column references, uses SELECT * on the table) for SQL found in strings / .sql files."""
    refs, star = [], False
    t_rx = _word(table)
    c_rx = _word(column) if column else None
    for rel in files:
        text = model.read(rel)
        if rel.endswith(".py"):
            tree = safe_parse(text)
            items = list(string_constants(tree)) if tree else []
        else:
            items = [(l, i) for i, l in enumerate(text.split("\n"), 1)]
        for s, lineno in items:
            if not SQL_WORD.search(s) or not t_rx.search(s):
                continue
            if re.search(r"select\s+\*|\.\*", s, re.I):
                star = True
            if c_rx is None or c_rx.search(s):
                refs.append({"file": rel, "line": lineno, "snippet": snippet(text, lineno)})
    return refs[:5], star


def _pretty(sid: str) -> str:
    return display_name(sid)


class ImpactAnalyzer:
    def __init__(self, base: DependencyModel, head: DependencyModel, changes: list[dict[str, Any]]):
        self.base, self.head, self.changes = base, head, changes
        self.services = {**base.services, **head.services}
        self.base_edges = base.edges
        self.union_edges: dict[tuple[str, str], tuple[Edge, str]] = {}
        for k, e in head.edges.items():
            self.union_edges[k] = (e, "existing" if k in base.edges else "added")
        for k, e in base.edges.items():
            self.union_edges.setdefault(k, (e, "removed"))
        self.per_change: dict[str, list[Assessment]] = {}

    # ------------------------------------------------------------ helpers
    def _consumer_files(self, consumer: str, contracts: list) -> tuple[list[str], list[str]]:
        primary = sorted({c.file for c in contracts if c.file and c.file.endswith((".py", ".js", ".ts"))})
        svc = self.head.services.get(consumer) or self.base.services.get(consumer)
        src = [f for f in (svc.source_files if svc else []) if f.endswith((".py", ".js", ".ts", ".sql", ".yaml", ".yml", ".json"))]
        primary = [f for f in primary if f in src or f in (svc.files if svc else [])]
        other = [f for f in src if f not in primary]
        return primary, other

    def _relevant_contracts(self, change: dict, edge: Edge) -> list:
        st, scope = change["scope_type"], change["scope"]
        if st == "http":
            return [c for c in edge.contracts if c.type == "http" and c.key == scope]
        if st == "event":
            return [c for c in edge.contracts if c.type in {"event", "config"} and c.key == scope]
        if st == "db":
            return [c for c in edge.contracts if c.type == "db" and c.key == scope]
        if st == "config":
            return list(edge.contracts)
        return []

    # ------------------------------------------------------------ assessment
    def assess(self, ch: dict, consumer: str, contracts: list) -> Assessment:
        kind, old, new = ch["kind"], ch.get("field_old"), ch.get("field_new")
        primary, other = self._consumer_files(consumer, contracts)
        site = contracts[0]
        site_ev = [{"file": site.file, "line": site.line, "snippet": snippet(self.head.read(site.file) or self.base.read(site.file), site.line)}] if site.file else []
        where = ch["scope"].replace("topic:", "event ").replace("table:", "table ")
        name = _pretty(consumer)

        if kind in FIELD_REMOVING:
            hits_p, hits_o = _refs(self.head, primary, old), _refs(self.head, other, old)
            action = f"renamed to `{new}`" if new and new != old else ("changed type" if kind.endswith("type_changed") else "removed")
            if hits_p:
                return Assessment(consumer, "CONFIRMED", f"{name} reads `{old}` ({hits_p[0]['file']}:{hits_p[0]['line']}), which was {action} in {where}.", hits_p, contracts[0].key)
            if hits_o:
                return Assessment(consumer, "POSSIBLE", f"{name} consumes {where} and references `{old}` in {hits_o[0]['file']}:{hits_o[0]['line']}, outside the call site.", hits_o, contracts[0].key)
            return Assessment(consumer, "UNLIKELY", f"{name} consumes {where} but no reference to `{old}` was found – likely unaffected; confirm with a contract test.", site_ev, contracts[0].key)

        if kind in {"endpoint_removed", "endpoint_path_changed", "event_removed", "table_removed", "table_renamed"}:
            return Assessment(consumer, "CONFIRMED", f"{name} uses {where}, which no longer exists" + (f" (moved to {new})" if kind == "endpoint_path_changed" else "") + ".", site_ev, contracts[0].key)

        if kind in {"request_field_required_added", "request_param_required_added"}:
            sends_p, sends_o = _refs(self.head, primary, new), _refs(self.head, other, new)
            if sends_p:
                return Assessment(consumer, "UNLIKELY", f"{name} already sends `{new}` to {where}.", sends_p, contracts[0].key)
            if sends_o:
                return Assessment(consumer, "POSSIBLE", f"{name} calls {where}; `{new}` appears in {sends_o[0]['file']} but not at the call site.", sends_o, contracts[0].key)
            return Assessment(consumer, "CONFIRMED", f"{name} calls {where} without sending the new required `{new}`.", site_ev, contracts[0].key)

        if kind in {"request_field_renamed", "request_field_removed", "request_field_type_changed", "request_param_removed", "request_param_type_changed"}:
            hits = _refs(self.head, primary + other, old)
            if hits and kind == "request_field_renamed":
                return Assessment(consumer, "CONFIRMED", f"{name} still sends `{old}` to {where}.", hits, contracts[0].key)
            if hits:
                return Assessment(consumer, "POSSIBLE", f"{name} sends `{old}` to {where}, which changed.", hits, contracts[0].key)
            return Assessment(consumer, "UNLIKELY", f"{name} calls {where} but does not reference `{old}`.", site_ev, contracts[0].key)

        if kind in ADDITIVE:
            strict = [{"file": f, "line": i, "snippet": l.strip()[:200]} for f in primary + other
                      for i, l in enumerate(self.head.read(f).split("\n"), 1) if STRICT_SCHEMA.search(l)][:3]
            if strict:
                return Assessment(consumer, "POSSIBLE", f"{name} uses a strict schema ({strict[0]['file']}:{strict[0]['line']}) that may reject the new field.", strict, contracts[0].key)
            return Assessment(consumer, "UNLIKELY", f"Additive change – {name} ignores unknown fields, so it stays compatible.", site_ev, contracts[0].key)

        if ch["scope_type"] == "db":
            table = ch.get("table") or ch["scope"].split(":", 1)[1]
            files = primary + other
            col = ch.get("field_old") or ch.get("column")
            if kind in {"column_renamed", "column_removed"}:
                refs, star = _sql_refs(self.head, files, table, col)
                if refs:
                    return Assessment(consumer, "CONFIRMED", f"{name} queries `{table}.{col}` ({refs[0]['file']}:{refs[0]['line']}), which no longer exists" + (f" (now `{new}`)" if new else "") + ".", refs, contracts[0].key)
                if star:
                    return Assessment(consumer, "POSSIBLE", f"{name} runs SELECT * on `{table}` and may depend on column order or name `{col}`.", site_ev, contracts[0].key)
                return Assessment(consumer, "UNLIKELY", f"{name} reads `{table}` but never references `{col}`.", site_ev, contracts[0].key)
            if kind == "column_added_required":
                ins = [r for r in _sql_refs(self.head, files, table, None)[0] if re.search(r"insert", r["snippet"], re.I)]
                if ins:
                    return Assessment(consumer, "POSSIBLE", f"{name} inserts into `{table}` and may not supply the new NOT NULL column.", ins, contracts[0].key)
                return Assessment(consumer, "UNLIKELY", f"{name} only reads `{table}`; the new column does not affect it.", site_ev, contracts[0].key)
            refs, _ = _sql_refs(self.head, files, table, col)
            if refs:
                return Assessment(consumer, "POSSIBLE", f"{name} uses `{table}.{col}`, whose type/constraint changed.", refs, contracts[0].key)
            return Assessment(consumer, "UNLIKELY", f"{name} reads `{table}` but does not use `{col}`.", site_ev, contracts[0].key)

        if ch["scope_type"] == "config":
            removed = ch.get("removed") or []
            if removed:
                hit = [c for c in contracts if any(c.key == f"topic:{t}" for t in removed)]
                if hit:
                    return Assessment(consumer, "CONFIRMED", f"{name} depends on {', '.join(removed)}, which this service no longer declares.", site_ev, hit[0].key)
            old_val = ch.get("old_value")
            files = primary + other + [c.file for c in contracts if c.file]
            if old_val and len(old_val) >= 3:
                hits = _refs(self.head, sorted(set(files)), old_val)
                if hits:
                    return Assessment(consumer, "CONFIRMED", f"{name} hard-codes the old value `{old_val}` ({hits[0]['file']}:{hits[0]['line']}).", hits, contracts[0].key)
            if ch["severity"] == "potentially_breaking":
                return Assessment(consumer, "POSSIBLE", f"{name} depends on this service; `{ch.get('config_key')}` changed, so its location/contract may differ.", site_ev, contracts[0].key)
            return Assessment(consumer, "UNLIKELY", f"{name} depends on this service but `{ch.get('config_key')}` is not a contract setting.", site_ev, contracts[0].key)

        status = "POSSIBLE" if ch["severity"] in {"breaking", "potentially_breaking"} else "UNLIKELY"
        return Assessment(consumer, status, f"{name} depends on {where}, which changed ({ch['title']}).", site_ev, contracts[0].key)

    # ------------------------------------------------------------ main
    def run(self) -> dict[str, Any]:
        info: dict[str, dict[str, Any]] = {}
        for sid, s in self.services.items():
            info[sid] = {
                "id": sid, "name": s.name, "impact": "NONE", "confidence": "NONE", "risk_level": "LOW",
                "reason": "No dependency on any changed service was found.", "evidence": [], "via": [], "caused_by": [],
                "_score": (-1, 0, 0), "_direct_edge": False,
            }
        sources: dict[str, list[dict]] = {}
        for ch in self.changes:
            if ch["service"] in info:
                sources.setdefault(ch["service"], []).append(ch)

        # --- direct consumers per change
        for ch in self.changes:
            src = ch["service"]
            if src not in info:
                continue
            assessments: list[Assessment] = []
            if ch["scope_type"] != "internal":
                for (consumer, provider), edge in self.base_edges.items():
                    if provider != src or consumer == src:
                        continue
                    contracts = self._relevant_contracts(ch, edge)
                    if contracts:
                        assessments.append(self.assess(ch, consumer, contracts))
                    else:
                        c0 = edge.contracts[0]
                        assessments.append(Assessment(
                            consumer, "UNLIKELY",
                            f"{_pretty(consumer)} depends on {_pretty(src)} through {', '.join(sorted({c.key for c in edge.contracts}))}, which this change does not touch.",
                            [{"file": c0.file, "line": c0.line, "snippet": snippet(self.head.read(c0.file) if c0.file else "", c0.line)}] if c0.file else [], None))
            # DB owners: stale references inside the owner's own code
            if ch["scope_type"] == "db" and ch["kind"] in {"column_renamed", "column_removed"}:
                svc = self.head.services.get(src)
                table, col = ch.get("table"), ch.get("field_old")
                if svc and table and col:
                    stale, _ = _sql_refs(self.head, [f for f in svc.source_files if f.endswith((".py", ".sql"))], table, col)
                    stale = [r for r in stale if not r["file"].endswith(".sql")]
                    if stale:
                        info[src]["evidence"] += stale
                        info[src]["reason_extra"] = f"Still queries `{table}.{col}` at {stale[0]['file']}:{stale[0]['line']} (not updated)."
            self.per_change[ch["id"]] = assessments
            for a in assessments:
                d = info[a.consumer]
                d["_direct_edge"] = True
                rank = RANK[a.status]
                sev = SEV_RANK[ch["severity"]]
                score = (rank, 1 if a.contract else 0, sev)  # real evidence beats "depends on something unchanged"
                if score > d["_score"]:
                    d.update(_score=score, confidence=a.status, reason=a.reason, via=[src, a.consumer])
                    d["impact"] = "DIRECT"
                if a.evidence:
                    for e in a.evidence:
                        if e not in d["evidence"]:
                            d["evidence"].append(e)
                if ch["id"] not in d["caused_by"]:
                    d["caused_by"].append(ch["id"])

        # --- sources
        for sid, chs in sources.items():
            d = info[sid]
            worst = max(chs, key=lambda c: SEV_RANK[c["severity"]])
            d.update(impact="SOURCE", confidence="NONE", caused_by=[c["id"] for c in chs])
            d["reason"] = f"Contains the change: {worst['title']}" + (f" (+{len(chs) - 1} more)" if len(chs) > 1 else "") + "."
            if d.get("reason_extra"):
                d["reason"] += " " + d["reason_extra"]
            d["risk_level"] = {3: "HIGH", 2: "MEDIUM"}.get(SEV_RANK[worst["severity"]], "LOW")
            d["via"] = [sid]

        # --- indirect propagation through the reverse dependency graph
        rg = nx.DiGraph()
        for (c, p), (_e, _st) in self.union_edges.items():
            rg.add_edge(p, c)  # reversed: provider → consumer
        impacting = {
            sid: d for sid, d in info.items()
            if d["impact"] == "DIRECT" and d["confidence"] in {"CONFIRMED", "POSSIBLE"}
            and any(SEV_RANK[c["severity"]] >= 2 for c in self.changes if c["id"] in d["caused_by"])
        }
        queue = deque(impacting)
        path = {sid: list(info[sid]["via"]) for sid in impacting}
        seen = set(impacting) | set(sources)
        while queue:
            cur = queue.popleft()
            if cur not in rg:
                continue
            for nxt in rg.successors(cur):
                if nxt in seen or info[nxt]["impact"] == "SOURCE":
                    continue
                if info[nxt]["confidence"] in {"CONFIRMED", "POSSIBLE"}:
                    continue
                seen.add(nxt)
                path[nxt] = path[cur] + [nxt]
                d = info[nxt]
                d.update(
                    impact="INDIRECT", confidence="POSSIBLE", via=path[nxt],
                    reason=f"{_pretty(nxt)} depends on {_pretty(cur)}, which is affected ({' → '.join(_pretty(x) for x in path[nxt])}); the break may propagate.",
                )
                cause = info[cur]["caused_by"]
                d["caused_by"] = sorted(set(d["caused_by"]) | set(cause))
                d["evidence"] = d["evidence"] or [e for e in info[cur]["evidence"][:1]]
                impacting[nxt] = d
                queue.append(nxt)

        # --- per-service risk level + cleanup
        for sid, d in info.items():
            if d["impact"] in {"DIRECT", "INDIRECT"}:
                worst = max((SEV_RANK[c["severity"]] for c in self.changes if c["id"] in d["caused_by"]), default=0)
                if d["confidence"] == "CONFIRMED":
                    d["risk_level"] = "HIGH" if worst >= 3 else "MEDIUM"
                elif d["confidence"] == "POSSIBLE":
                    d["risk_level"] = "MEDIUM" if worst >= 2 else "LOW"
                else:
                    d["risk_level"] = "LOW"
            for k in ("_score", "_direct_edge", "reason_extra"):
                d.pop(k, None)

        return {"services": info, "graph": self._graph(info), "per_change": self.per_change, "sources": sorted(sources)}

    # ------------------------------------------------------------ graph for the UI
    def _graph(self, info: dict[str, dict]) -> dict[str, Any]:
        nodes = []
        for sid, s in self.services.items():
            d = info[sid]
            nodes.append({
                "id": sid, "name": s.name, "port": s.port, "critical": s.critical, "impact": d["impact"],
                "confidence": d["confidence"], "risk_level": d["risk_level"], "endpoints": len(s.endpoints),
            })
        edges = []
        for (c, p), (edge, status) in sorted(self.union_edges.items()):
            dc = info[c]
            impacted = "NONE"
            if dc["impact"] in {"DIRECT", "INDIRECT"} and dc["confidence"] in {"CONFIRMED", "POSSIBLE"} and len(dc["via"]) >= 2 and dc["via"][-2] == p:
                impacted = dc["confidence"]
            edges.append({
                "id": f"{c}->{p}", "source": c, "target": p, "kinds": edge.kinds,
                "contracts": [x.as_dict() for x in edge.contracts], "status": status, "impacted": impacted,
            })
        return {"nodes": nodes, "edges": edges}
