"""Change Detection Engine.

Compares the base tree with the patched ("head") tree and reports *semantic* changes, not just changed lines:

* Python  – routes, response models / dict payloads, request models, parameters, event payloads, signatures
* OpenAPI – operations, request / response schemas
* SQL     – CREATE TABLE snapshots and ALTER / DROP statements
* Config  – YAML / JSON / .env / INI keys (ports, URLs, topics …)

Everything is deterministic parsing (AST / YAML / regex); no LLM is involved.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from ..utils.diffing import FilePatch
from ..utils.pyparse import extract_contract
from .dependency_engine import is_test_file, norm_endpoint

MAX_DISPLAY_CHARS = 200_000
LANG = {
    ".py": "python", ".yaml": "yaml", ".yml": "yaml", ".json": "json", ".sql": "sql", ".md": "markdown",
    ".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".jsx": "javascript", ".toml": "ini",
    ".ini": "ini", ".cfg": "ini", ".xml": "xml", ".proto": "protobuf",
}
CONFIG_SENSITIVE = ("port", "url", "host", "endpoint", "topic", "queue", "publishes", "subscribes", "database",
                    "dsn", "table", "schema", "owns_tables", "depends_on", "name", "broker")


@dataclass
class ChangeSet:
    changes: list[dict[str, Any]] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- rename inference
def _tokens(name: str) -> set[str]:
    return {t for t in re.split(r"[_\W]+|(?<=[a-z])(?=[A-Z])", name.lower()) if t}


def similarity(a: str, b: str) -> float:
    score = SequenceMatcher(None, a.lower(), b.lower()).ratio()
    if a.lower() in b.lower() or b.lower() in a.lower():
        score = max(score, 0.7)
    ta, tb = _tokens(a), _tokens(b)
    if ta and tb:
        score = max(score, len(ta & tb) / len(ta | tb))
    return score


def pair_renames(removed: dict[str, Any], added: dict[str, Any]):
    """Pair removed/added names that look like a rename. Returns (pairs[(old,new,confidence)], removed_left, added_left)."""
    rem, add = dict(removed), dict(added)
    pairs: list[tuple[str, str, str]] = []
    # 1) identical value/type and a name that is at least vaguely similar (or the only candidates)
    for o in list(rem):
        ov = rem.get(o)
        if ov is None:
            continue
        cands = [n for n, nv in add.items() if nv == ov]
        best = max(cands, key=lambda n: similarity(o, n), default=None)
        if best is not None and (similarity(o, best) >= 0.35 or (len(rem) == 1 and len(add) == 1)):
            pairs.append((o, best, "high" if similarity(o, best) >= 0.5 else "medium"))
            rem.pop(o), add.pop(best)
    # 2) greedy best name similarity
    while rem and add:
        o, n = max(((o, n) for o in rem for n in add), key=lambda p: similarity(*p))
        if similarity(o, n) < 0.5:
            break
        pairs.append((o, n, "medium"))
        rem.pop(o), add.pop(n)
    # 3) a lone removed + lone added field is most likely a rename
    if len(rem) == 1 and len(add) == 1:
        (o,), (n,) = list(rem), list(add)
        pairs.append((o, n, "low"))
        rem.clear(), add.clear()
    return pairs, rem, add


# ---------------------------------------------------------------- change factory
def _mk(service: str | None, kind: str, scope: str, scope_type: str, severity: str, title: str, description: str,
        file: str, line: int | None = None, old: str | None = None, new: str | None = None, source: str = "code",
        **extra: Any) -> dict[str, Any]:
    return {
        "service": service, "kind": kind, "scope": scope, "scope_type": scope_type, "severity": severity,
        "title": title, "description": description, "old": old, "new": new, "file": file, "line": line,
        "sources": [source], **extra,
    }


def _field_label(name: str, meta: dict[str, Any] | None) -> str:
    meta = meta or {}
    if meta.get("type"):
        return f"{name}: {meta['type']}"
    if meta.get("value") is not None:
        return f'"{name}": {meta["value"]}'
    return name


def _conf_note(conf: str) -> str:
    return "" if conf == "high" else " (rename inferred from the removed/added field pair)"


# ---------------------------------------------------------------- generic field-set diff
def diff_fields(old: dict[str, dict], new: dict[str, dict]):
    """Yield dicts describing removed / added / renamed / type-changed fields."""
    removed = {k: (v.get("type") or v.get("value")) for k, v in old.items() if k not in new}
    added = {k: (v.get("type") or v.get("value")) for k, v in new.items() if k not in old}
    pairs, rem_left, add_left = pair_renames(removed, added)
    for o, n, conf in pairs:
        yield {"op": "renamed", "old": o, "new": n, "conf": conf, "old_meta": old[o], "new_meta": new[n]}
    for o in rem_left:
        yield {"op": "removed", "old": o, "old_meta": old[o]}
    for n in add_left:
        yield {"op": "added", "new": n, "new_meta": new[n]}
    for k in old.keys() & new.keys():
        ot, nt = old[k].get("type"), new[k].get("type")
        if ot and nt and ot != nt:
            yield {"op": "type_changed", "old": k, "new": k, "old_meta": old[k], "new_meta": new[k]}
        elif old[k].get("required") is False and new[k].get("required") is True:
            yield {"op": "became_required", "old": k, "new": k, "old_meta": old[k], "new_meta": new[k]}


def _response_changes(service, file, scope_type, scope, display, old_f, new_f, source, line_hint) -> list[dict]:
    out = []
    noun = "event payload field" if scope_type == "event" else "response field"
    prefix = "event" if scope_type == "event" else "response"
    for d in diff_fields(old_f, new_f):
        op = d["op"]
        ln = (d.get("new_meta") or d.get("old_meta") or {}).get("line") or line_hint
        if op == "renamed":
            out.append(_mk(service, f"{prefix}_field_renamed", scope, scope_type, "breaking",
                           f"{noun.capitalize()} `{d['old']}` renamed to `{d['new']}` in {display}",
                           f"Consumers that read `{d['old']}` will no longer find it.{_conf_note(d['conf'])}",
                           file, ln, _field_label(d["old"], d["old_meta"]), _field_label(d["new"], d["new_meta"]), source,
                           field_old=d["old"], field_new=d["new"], confidence=d["conf"]))
        elif op == "removed":
            out.append(_mk(service, f"{prefix}_field_removed", scope, scope_type, "breaking",
                           f"{noun.capitalize()} `{d['old']}` removed from {display}",
                           f"Consumers that read `{d['old']}` will break.",
                           file, ln, _field_label(d["old"], d["old_meta"]), None, source, field_old=d["old"], field_new=None))
        elif op == "added":
            out.append(_mk(service, f"{prefix}_field_added", scope, scope_type, "non_breaking",
                           f"New {noun} `{d['new']}` added to {display}",
                           "Additive change – tolerant consumers ignore unknown fields.",
                           file, ln, None, _field_label(d["new"], d["new_meta"]), source, field_old=None, field_new=d["new"]))
        elif op == "type_changed":
            out.append(_mk(service, f"{prefix}_field_type_changed", scope, scope_type, "breaking",
                           f"Type of {noun} `{d['old']}` changed in {display}",
                           f"`{d['old']}` changed from {d['old_meta'].get('type')} to {d['new_meta'].get('type')}.",
                           file, ln, _field_label(d["old"], d["old_meta"]), _field_label(d["new"], d["new_meta"]), source,
                           field_old=d["old"], field_new=d["new"]))
        elif op == "became_required" and scope_type == "http":
            pass  # response fields becoming "required" never break consumers
    return out


def _request_changes(service, file, scope, display, old_f, new_f, source, line_hint) -> list[dict]:
    out = []
    for d in diff_fields(old_f, new_f):
        op = d["op"]
        ln = (d.get("new_meta") or d.get("old_meta") or {}).get("line") or line_hint
        if op == "renamed":
            out.append(_mk(service, "request_field_renamed", scope, "http", "breaking",
                           f"Request field `{d['old']}` renamed to `{d['new']}` in {display}",
                           f"Callers still sending `{d['old']}` will be rejected or ignored.{_conf_note(d['conf'])}",
                           file, ln, _field_label(d["old"], d["old_meta"]), _field_label(d["new"], d["new_meta"]), source,
                           field_old=d["old"], field_new=d["new"], direction="request"))
        elif op == "removed":
            out.append(_mk(service, "request_field_removed", scope, "http", "potentially_breaking",
                           f"Request field `{d['old']}` removed from {display}",
                           "Callers that still send it may be rejected (strict schemas) or silently lose behaviour.",
                           file, ln, _field_label(d["old"], d["old_meta"]), None, source, field_old=d["old"], field_new=None, direction="request"))
        elif op == "added":
            required = d["new_meta"].get("required", False)
            out.append(_mk(service, "request_field_required_added" if required else "request_field_added", scope, "http",
                           "breaking" if required else "non_breaking",
                           f"New {'required ' if required else 'optional '}request field `{d['new']}` in {display}",
                           "Callers that do not send this field will get validation errors." if required else "Optional – existing callers are unaffected.",
                           file, ln, None, _field_label(d["new"], d["new_meta"]), source, field_old=None, field_new=d["new"], direction="request"))
        elif op == "became_required":
            out.append(_mk(service, "request_field_required_added", scope, "http", "breaking",
                           f"Request field `{d['old']}` is now required in {display}",
                           "Callers that omit it will get validation errors.",
                           file, ln, _field_label(d["old"], d["old_meta"]), _field_label(d["new"], d["new_meta"]), source,
                           field_old=d["old"], field_new=d["new"], direction="request"))
        elif op == "type_changed":
            out.append(_mk(service, "request_field_type_changed", scope, "http", "potentially_breaking",
                           f"Type of request field `{d['old']}` changed in {display}",
                           f"{d['old_meta'].get('type')} → {d['new_meta'].get('type')}",
                           file, ln, _field_label(d["old"], d["old_meta"]), _field_label(d["new"], d["new_meta"]), source,
                           field_old=d["old"], field_new=d["new"], direction="request"))
    return out


def _param_changes(service, file, scope, display, old_p: list[dict], new_p: list[dict], line) -> list[dict]:
    out = []
    o = {p["name"]: p for p in old_p if p["kind"] == "query"}
    n = {p["name"]: p for p in new_p if p["kind"] == "query"}
    for name in n.keys() - o.keys():
        if n[name]["required"]:
            out.append(_mk(service, "request_param_required_added", scope, "http", "breaking",
                           f"New required parameter `{name}` on {display}", "Existing callers do not send it.",
                           file, line, None, f"{name}: {n[name]['type'] or 'any'}", field_old=None, field_new=name, direction="request"))
    for name in o.keys() - n.keys():
        out.append(_mk(service, "request_param_removed", scope, "http", "potentially_breaking",
                       f"Parameter `{name}` removed from {display}", "Callers that still send it may be rejected or silently ignored.",
                       file, line, f"{name}: {o[name]['type'] or 'any'}", None, field_old=name, field_new=None, direction="request"))
    for name in o.keys() & n.keys():
        if o[name]["type"] != n[name]["type"]:
            out.append(_mk(service, "request_param_type_changed", scope, "http", "potentially_breaking",
                           f"Type of parameter `{name}` changed on {display}", f"{o[name]['type']} → {n[name]['type']}",
                           file, line, f"{name}: {o[name]['type']}", f"{name}: {n[name]['type']}", field_old=name, field_new=name, direction="request"))
        elif not o[name]["required"] and n[name]["required"]:
            out.append(_mk(service, "request_param_required_added", scope, "http", "breaking",
                           f"Parameter `{name}` is now required on {display}", "Callers that omit it will fail.",
                           file, line, f"{name}: optional", f"{name}: required", field_old=name, field_new=name, direction="request"))
    return out


# ---------------------------------------------------------------- Python
def _sig(name: str, params: list[dict]) -> str:
    return f"{name}({', '.join(p['name'] + ('' if p['required'] else '=…') for p in params)})"


def analyze_python(service: str | None, rel: str, old_src: str | None, new_src: str | None, notes: list[str]) -> list[dict]:
    empty = {"models": {}, "routes": {}, "functions": {}, "events": {}}
    oc = extract_contract(old_src) if old_src else empty
    nc = extract_contract(new_src) if new_src else empty
    if oc is None or nc is None:
        notes.append(f"{rel} could not be parsed as Python (syntax error?); only the textual diff is shown.")
        return []
    out: list[dict] = []
    reported_funcs: set[str] = set()

    # ---- HTTP routes
    o_routes, n_routes = oc["routes"], nc["routes"]
    removed, added = set(o_routes) - set(n_routes), set(n_routes) - set(o_routes)
    for ok in sorted(removed):
        meth = ok.split(" ", 1)[0]
        moved = next((nk for nk in sorted(added) if nk.split(" ", 1)[0] == meth and n_routes[nk]["function"] == o_routes[ok]["function"]), None)
        if moved:
            added.discard(moved)
            reported_funcs.add(o_routes[ok]["function"])
            out.append(_mk(service, "endpoint_path_changed", norm_endpoint(*ok.split(" ", 1)), "http", "breaking",
                           f"Endpoint moved: {ok} → {moved}", "Callers of the old URL will receive 404.", rel, n_routes[moved]["line"], ok, moved,
                           field_old=ok, field_new=moved))
        else:
            reported_funcs.add(o_routes[ok]["function"])
            out.append(_mk(service, "endpoint_removed", norm_endpoint(*ok.split(" ", 1)), "http", "breaking",
                           f"Endpoint removed: {ok}", "Every caller of this endpoint will fail.", rel, o_routes[ok]["line"], ok, None, field_old=ok))
    for nk in sorted(added):
        reported_funcs.add(n_routes[nk]["function"])
        out.append(_mk(service, "endpoint_added", norm_endpoint(*nk.split(" ", 1)), "http", "non_breaking",
                       f"New endpoint: {nk}", "Additive change.", rel, n_routes[nk]["line"], None, nk, field_new=nk))
    for key in sorted(set(o_routes) & set(n_routes)):
        o, n = o_routes[key], n_routes[key]
        scope = norm_endpoint(*key.split(" ", 1))
        before = len(out)
        out += _response_changes(service, rel, "http", scope, key, o["response_fields"], n["response_fields"], "code", n["line"])
        out += _request_changes(service, rel, scope, key, o["request_fields"], n["request_fields"], "code", n["line"])
        out += _param_changes(service, rel, scope, key, o["params"], n["params"], n["line"])
        if len(out) > before:
            reported_funcs.add(n["function"])
        elif o["hash"] != n["hash"]:
            out.append(_mk(service, "function_modified", f"function:{n['function']}", "internal", "internal",
                           f"Handler `{n['function']}` modified ({key})", "Implementation changed; the endpoint contract (fields, parameters) is unchanged.",
                           rel, n["line"], None, None))

    # ---- events
    for topic in sorted(set(oc["events"]) | set(nc["events"])):
        o, n = oc["events"].get(topic), nc["events"].get(topic)
        scope = f"topic:{topic}"
        if o and not n:
            out.append(_mk(service, "event_removed", scope, "event", "breaking", f"Event `{topic}` is no longer published",
                           "Subscribers will stop receiving it.", rel, o["line"], topic, None))
        elif n and not o:
            out.append(_mk(service, "event_added", scope, "event", "non_breaking", f"New event `{topic}` published", "Additive change.",
                           rel, n["line"], None, topic))
        elif o and n:
            out += _response_changes(service, rel, "event", scope, f"event `{topic}`", o["fields"], n["fields"], "code", n["line"])

    # ---- plain functions (internal API)
    for name in sorted(set(oc["functions"]) | set(nc["functions"])):
        o, n = oc["functions"].get(name), nc["functions"].get(name)
        if o and n:
            if _sig(name, o["params"]) != _sig(name, n["params"]) or [p["type"] for p in o["params"]] != [p["type"] for p in n["params"]]:
                out.append(_mk(service, "function_signature_changed", f"function:{name}", "internal", "internal",
                               f"Signature of `{name}` changed",
                               "Internal function – callers inside this service must be updated; other services are not exposed unless this is a shared library.",
                               rel, n["line"], _sig(name, o["params"]), _sig(name, n["params"])))
            elif o["hash"] != n["hash"]:
                out.append(_mk(service, "function_modified", f"function:{name}", "internal", "internal",
                               f"Function `{name}` modified", "Implementation changed; its signature is unchanged.", rel, n["line"]))
        elif n and not o:
            out.append(_mk(service, "function_added", f"function:{name}", "internal", "internal", f"New function `{name}`", "", rel, n["line"], None, _sig(name, n["params"])))
        elif o and not n and o["public"]:
            out.append(_mk(service, "function_removed", f"function:{name}", "internal", "internal", f"Function `{name}` removed",
                           "Make sure no other module still calls it.", rel, o["line"], _sig(name, o["params"]), None))
    _ = reported_funcs
    return out


# ---------------------------------------------------------------- OpenAPI
def _load(text: str | None) -> dict:
    if not text:
        return {}
    try:
        data = yaml.safe_load(text)
        return data if isinstance(data, dict) else {}
    except yaml.YAMLError:
        return {}


def is_openapi(rel: str, data: dict) -> bool:
    name = PurePosixPath(rel).name.lower()
    return name.startswith(("openapi", "swagger")) or "openapi" in data or "swagger" in data


def _resolve(schema: Any, spec: dict, depth: int = 0) -> dict:
    if not isinstance(schema, dict) or depth > 6:
        return {}
    if "$ref" in schema and isinstance(schema["$ref"], str) and schema["$ref"].startswith("#/"):
        node: Any = spec
        for part in schema["$ref"][2:].split("/"):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        return _resolve(node, spec, depth + 1)
    merged: dict = {k: v for k, v in schema.items() if k != "allOf"}
    for sub in schema.get("allOf", []) or []:
        r = _resolve(sub, spec, depth + 1)
        merged.setdefault("properties", {}).update(r.get("properties", {}))
        merged["required"] = list(set(merged.get("required", [])) | set(r.get("required", [])))
    if merged.get("type") == "array" and "items" in merged:
        inner = _resolve(merged["items"], spec, depth + 1)
        return inner or merged
    return merged


def _schema_fields(schema: Any, spec: dict) -> dict[str, dict]:
    s = _resolve(schema, spec)
    req = set(s.get("required", []) or [])
    out = {}
    for name, prop in (s.get("properties") or {}).items():
        p = _resolve(prop, spec) if isinstance(prop, dict) and "$ref" in prop else (prop if isinstance(prop, dict) else {})
        out[name] = {"type": p.get("type") or ("object" if "properties" in p else None), "required": name in req}
    return out


def parse_openapi(data: dict) -> dict[str, dict]:
    ops: dict[str, dict] = {}
    for path, item in (data.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        shared = item.get("parameters") or []
        for meth, op in item.items():
            if meth.lower() not in {"get", "post", "put", "patch", "delete", "head", "options"} or not isinstance(op, dict):
                continue
            resp = op.get("responses") or {}
            code = next((c for c in sorted(map(str, resp)) if c.startswith("2")), None) or ("default" if "default" in resp else None)
            r_schema = None
            if code is not None:
                content = (resp.get(code) or resp.get(int(code)) if code.isdigit() else resp.get(code)) or {}
                content = (content.get("content") or {}) if isinstance(content, dict) else {}
                r_schema = (content.get("application/json") or next(iter(content.values()), {}) or {}).get("schema")
            body = ((op.get("requestBody") or {}).get("content") or {})
            q_schema = (body.get("application/json") or next(iter(body.values()), {}) or {}).get("schema") if body else None
            params = []
            for p in list(shared) + list(op.get("parameters") or []):
                p = _resolve(p, data) if isinstance(p, dict) and "$ref" in p else p
                if isinstance(p, dict) and p.get("in") in {"query", "header"}:
                    params.append({"name": p.get("name"), "kind": "query", "required": bool(p.get("required")),
                                   "type": (p.get("schema") or {}).get("type")})
            ops[f"{meth.upper()} {path}"] = {
                "response_fields": _schema_fields(r_schema, data) if r_schema else {},
                "request_fields": _schema_fields(q_schema, data) if q_schema else {},
                "params": params,
            }
    return ops


def analyze_openapi(service: str | None, rel: str, old_text: str | None, new_text: str | None, notes: list[str]) -> list[dict]:
    old, new = _load(old_text), _load(new_text)
    if not new and new_text:
        notes.append(f"{rel} is not valid YAML/JSON; OpenAPI comparison skipped.")
        return []
    o_ops, n_ops = parse_openapi(old), parse_openapi(new)
    out: list[dict] = []
    for key in sorted(set(o_ops) | set(n_ops)):
        scope = norm_endpoint(*key.split(" ", 1))
        if key in o_ops and key not in n_ops:
            out.append(_mk(service, "endpoint_removed", scope, "http", "breaking", f"Endpoint removed: {key}",
                           "Every caller of this endpoint will fail.", rel, None, key, None, "openapi", field_old=key))
        elif key in n_ops and key not in o_ops:
            out.append(_mk(service, "endpoint_added", scope, "http", "non_breaking", f"New endpoint: {key}", "Additive change.",
                           rel, None, None, key, "openapi", field_new=key))
        else:
            o, n = o_ops[key], n_ops[key]
            out += _response_changes(service, rel, "http", scope, key, o["response_fields"], n["response_fields"], "openapi", None)
            out += _request_changes(service, rel, scope, key, o["request_fields"], n["request_fields"], "openapi", None)
            out += _param_changes(service, rel, scope, key, o["params"], n["params"], None)
    return out


# ---------------------------------------------------------------- SQL
_CONSTRAINT_START = ("primary key", "foreign key", "unique", "check", "constraint", "index", "key ", "exclude", "like ", "fulltext", "spatial")
_TYPE_RE = re.compile(r"^([A-Za-z_][\w]*(?:\s*\([^)]*\))?(?:\s+(?:precision|varying|with(?:out)? time zone))*)", re.I)


def _split_top(body: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return parts


def _unquote(name: str) -> str:
    return name.strip().strip('`"[]').lower()


def parse_sql_schema(text: str) -> dict[str, dict[str, dict]]:
    tables: dict[str, dict[str, dict]] = {}
    for m in re.finditer(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([\w.\"`\[\]]+)\s*\(", text, re.I):
        name = _unquote(m.group(1).split(".")[-1])
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            i += 1
        cols: dict[str, dict] = {}
        for part in _split_top(text[m.end(): i - 1]):
            p = re.sub(r"--.*", "", part).strip()
            if not p or p.lower().startswith(_CONSTRAINT_START):
                continue
            tok = re.match(r"([\w\"`\[\]]+)\s*(.*)", p, re.S)
            if not tok:
                continue
            rest = tok.group(2)
            tm = _TYPE_RE.match(rest.strip())
            low = rest.lower()
            cols[_unquote(tok.group(1))] = {
                "type": re.sub(r"\s+", " ", tm.group(1)).lower() if tm else "",
                "not_null": "not null" in low or "primary key" in low,
                "default": "default" in low or "auto_increment" in low or "autoincrement" in low or "serial" in low,
            }
        tables[name] = cols
    return tables


_ALTER = [
    ("rename_col", re.compile(r"alter\s+table\s+(?:if\s+exists\s+)?([\w.\"`]+)\s+rename\s+column\s+([\w\"`]+)\s+to\s+([\w\"`]+)", re.I)),
    ("change_col", re.compile(r"alter\s+table\s+([\w.\"`]+)\s+change\s+(?:column\s+)?([\w\"`]+)\s+([\w\"`]+)\s+([^;,]+)", re.I)),
    ("drop_col", re.compile(r"alter\s+table\s+(?:if\s+exists\s+)?([\w.\"`]+)\s+drop\s+column\s+(?:if\s+exists\s+)?([\w\"`]+)", re.I)),
    ("add_col", re.compile(r"alter\s+table\s+(?:if\s+exists\s+)?([\w.\"`]+)\s+add\s+(?:column\s+)?(?:if\s+not\s+exists\s+)?([\w\"`]+)\s+([^;,]+)", re.I)),
    ("type_col", re.compile(r"alter\s+table\s+(?:if\s+exists\s+)?([\w.\"`]+)\s+(?:alter\s+column|modify\s+(?:column\s+)?)\s*([\w\"`]+)\s+(?:set\s+data\s+)?(?:type\s+)?([^;,]+)", re.I)),
    ("rename_tbl", re.compile(r"alter\s+table\s+(?:if\s+exists\s+)?([\w.\"`]+)\s+rename\s+to\s+([\w\"`]+)", re.I)),
    ("drop_tbl", re.compile(r"drop\s+table\s+(?:if\s+exists\s+)?([\w.\"`]+)", re.I)),
]


def analyze_sql(service: str | None, rel: str, old_text: str | None, new_text: str | None, added_text: str, notes: list[str]) -> list[dict]:
    out: list[dict] = []
    o_s, n_s = parse_sql_schema(old_text or ""), parse_sql_schema(new_text or "")
    for t in sorted(set(o_s) | set(n_s)):
        scope = f"table:{t}"
        if t in o_s and t not in n_s:
            out.append(_mk(service, "table_removed", scope, "db", "breaking", f"Table `{t}` removed from the schema",
                           "Every service that reads or writes this table will fail.", rel, None, f"CREATE TABLE {t}", None, "sql", table=t, column=None))
        elif t in n_s and t not in o_s:
            out.append(_mk(service, "table_added", scope, "db", "non_breaking", f"New table `{t}`", "Additive change.", rel, None, None, f"CREATE TABLE {t}", "sql", table=t))
        else:
            o_cols, n_cols = o_s[t], n_s[t]
            removed = {c: o_cols[c]["type"] for c in o_cols if c not in n_cols}
            added = {c: n_cols[c]["type"] for c in n_cols if c not in o_cols}
            pairs, rem_left, add_left = pair_renames(removed, added)
            for o, n, conf in pairs:
                out.append(_mk(service, "column_renamed", scope, "db", "breaking", f"Column `{t}.{o}` renamed to `{n}`",
                               f"Queries that reference `{o}` will fail.{_conf_note(conf)}", rel, None, f"{o} {o_cols[o]['type']}".upper(), f"{n} {n_cols[n]['type']}".upper(), "sql",
                               table=t, column=o, field_old=o, field_new=n, confidence=conf))
            for o in rem_left:
                out.append(_mk(service, "column_removed", scope, "db", "breaking", f"Column `{t}.{o}` removed",
                               "Queries that reference it will fail.", rel, None, f"{o} {o_cols[o]['type']}".upper(), None, "sql", table=t, column=o, field_old=o, field_new=None))
            for n in add_left:
                risky = n_cols[n]["not_null"] and not n_cols[n]["default"]
                out.append(_mk(service, "column_added_required" if risky else "column_added", scope, "db", "potentially_breaking" if risky else "non_breaking",
                               f"New {'NOT NULL ' if risky else ''}column `{t}.{n}`",
                               "Writers that do not supply a value will fail." if risky else "Additive change.", rel, None, None, f"{n} {n_cols[n]['type']}".upper(), "sql",
                               table=t, column=n, field_old=None, field_new=n))
            for c in sorted(o_cols.keys() & n_cols.keys()):
                if o_cols[c]["type"] != n_cols[c]["type"]:
                    out.append(_mk(service, "column_type_changed", scope, "db", "potentially_breaking", f"Type of `{t}.{c}` changed",
                                   f"{o_cols[c]['type']} → {n_cols[c]['type']}", rel, None, f"{c} {o_cols[c]['type']}".upper(), f"{c} {n_cols[c]['type']}".upper(), "sql",
                                   table=t, column=c, field_old=c, field_new=c))
                elif not o_cols[c]["not_null"] and n_cols[c]["not_null"]:
                    out.append(_mk(service, "column_constraint_tightened", scope, "db", "potentially_breaking", f"`{t}.{c}` is now NOT NULL",
                                   "Writers inserting NULL will fail.", rel, None, f"{c} NULL", f"{c} NOT NULL", "sql", table=t, column=c, field_old=c, field_new=c))
    # ALTER / DROP statements that appear in added lines (migration files)
    for kind, rx in _ALTER:
        for m in rx.finditer(added_text):
            g = [_unquote(x.split(".")[-1]) if i < 3 else x.strip() for i, x in enumerate(m.groups())]
            t = g[0]
            scope = f"table:{t}"
            if kind == "rename_col":
                out.append(_mk(service, "column_renamed", scope, "db", "breaking", f"Column `{t}.{g[1]}` renamed to `{g[2]}`", f"Queries that reference `{g[1]}` will fail.",
                               rel, None, g[1], g[2], "sql", table=t, column=g[1], field_old=g[1], field_new=g[2]))
            elif kind == "change_col":
                out.append(_mk(service, "column_renamed", scope, "db", "breaking", f"Column `{t}.{g[1]}` renamed to `{g[2]}`", f"Queries that reference `{g[1]}` will fail.",
                               rel, None, g[1], g[2], "sql", table=t, column=g[1], field_old=g[1], field_new=g[2]))
            elif kind == "drop_col":
                out.append(_mk(service, "column_removed", scope, "db", "breaking", f"Column `{t}.{g[1]}` removed", "Queries that reference it will fail.",
                               rel, None, g[1], None, "sql", table=t, column=g[1], field_old=g[1], field_new=None))
            elif kind == "add_col":
                low = g[2].lower()
                risky = "not null" in low and "default" not in low
                out.append(_mk(service, "column_added_required" if risky else "column_added", scope, "db", "potentially_breaking" if risky else "non_breaking",
                               f"New {'NOT NULL ' if risky else ''}column `{t}.{g[1]}`", "Writers that do not supply a value will fail." if risky else "Additive change.",
                               rel, None, None, f"{g[1]} {g[2]}", "sql", table=t, column=g[1], field_old=None, field_new=g[1]))
            elif kind == "type_col":
                out.append(_mk(service, "column_type_changed", scope, "db", "potentially_breaking", f"Type of `{t}.{g[1]}` changed", g[2],
                               rel, None, None, f"{g[1]} {g[2]}", "sql", table=t, column=g[1], field_old=g[1], field_new=g[1]))
            elif kind == "rename_tbl":
                out.append(_mk(service, "table_renamed", scope, "db", "breaking", f"Table `{t}` renamed to `{g[1]}`", "Every query against the old name will fail.",
                               rel, None, t, g[1], "sql", table=t, column=None, field_old=t, field_new=g[1]))
            elif kind == "drop_tbl":
                out.append(_mk(service, "table_removed", scope, "db", "breaking", f"Table `{t}` dropped", "Every service using this table will fail.",
                               rel, None, t, None, "sql", table=t, column=None))
    return out


# ---------------------------------------------------------------- config
def _flatten(data: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(data, list) and all(not isinstance(x, (dict, list)) for x in data):
        out[prefix] = sorted(map(str, data))
    elif isinstance(data, list):
        for i, v in enumerate(data):
            out.update(_flatten(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = data
    return out


def _parse_config(rel: str, text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    name = PurePosixPath(rel).name.lower()
    if name.endswith((".yaml", ".yml")):
        return _flatten(_load(text))
    if name.endswith(".json"):
        try:
            return _flatten(json.loads(text))
        except json.JSONDecodeError:
            return {}
    flat = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", ";", "[")) and "=" in line:
            k, v = line.split("=", 1)
            flat[k.strip()] = v.strip().strip('"\'')
    return flat


def analyze_config(service: str | None, rel: str, old_text: str | None, new_text: str | None) -> list[dict]:
    o, n = _parse_config(rel, old_text), _parse_config(rel, new_text)
    out = []
    for key in sorted(set(o) | set(n)):
        ov, nv = o.get(key), n.get(key)
        if ov == nv:
            continue
        sensitive = any(w in key.lower() for w in CONFIG_SENSITIVE)
        if isinstance(ov, list) or isinstance(nv, list):
            ol, nl = set(ov or []), set(nv or [])
            removed, added = ol - nl, nl - ol
            desc = []
            if removed:
                desc.append(f"removed {', '.join(sorted(removed))}")
            if added:
                desc.append(f"added {', '.join(sorted(added))}")
            out.append(_mk(service, "config_changed", f"config:{key}", "config", "potentially_breaking" if removed else "non_breaking",
                           f"Configuration `{key}` changed", "; ".join(desc).capitalize() + ".", rel, None,
                           ", ".join(sorted(ol)) or None, ", ".join(sorted(nl)) or None, "config", config_key=key, removed=sorted(removed), added=sorted(added)))
            continue
        out.append(_mk(service, "config_changed", f"config:{key}", "config", "potentially_breaking" if sensitive else "non_breaking",
                       f"Configuration `{key}` changed",
                       "Consumers that hard-code the old value may be unable to reach this service." if sensitive else "Value changed.",
                       rel, None, None if ov is None else f"{key}: {ov}", None if nv is None else f"{key}: {nv}", "config",
                       config_key=key, old_value=None if ov is None else str(ov), new_value=None if nv is None else str(nv)))
    return out


# ---------------------------------------------------------------- orchestrator
def _read(root: Path, rel: str | None) -> str | None:
    if rel is None:
        return None
    p = root / rel
    try:
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
    except OSError:
        return None


def _merge(changes: list[dict]) -> list[dict]:
    merged: dict[tuple, dict] = {}
    for c in changes:
        key = (c["service"], c["kind"], c["scope"], c.get("field_old"), c.get("field_new"), c.get("column"), c.get("config_key"), c["file"] if c["scope_type"] == "internal" else None)
        if key in merged:
            m = merged[key]
            for s in c["sources"]:
                if s not in m["sources"]:
                    m["sources"].append(s)
            if m["line"] is None and c["line"] is not None:
                m["line"], m["file"] = c["line"], c["file"]
        else:
            merged[key] = c
    return list(merged.values())


def detect_changes(base_root: Path, head_root: Path, patches: list[FilePatch], service_ids: set[str]) -> ChangeSet:
    cs = ChangeSet()
    for fp in patches:
        rel_new, rel_old = fp.new_path, fp.old_path
        rel = fp.path
        service = PurePosixPath(rel).parts[0] if len(PurePosixPath(rel).parts) > 1 and PurePosixPath(rel).parts[0] in service_ids else None
        old_text, new_text = _read(base_root, rel_old), _read(head_root, rel_new)
        ext = PurePosixPath(rel).suffix.lower()
        truncated = len(old_text or "") > MAX_DISPLAY_CHARS or len(new_text or "") > MAX_DISPLAY_CHARS
        cs.files.append({
            "path": rel, "status": fp.status, "service": service, "additions": fp.additions, "deletions": fp.deletions,
            "language": LANG.get(ext, "plaintext"), "old": (old_text or "")[:MAX_DISPLAY_CHARS], "new": (new_text or "")[:MAX_DISPLAY_CHARS],
            "patch": fp.raw[:MAX_DISPLAY_CHARS], "truncated": truncated,
        })
        try:
            if ext == ".py":
                if is_test_file(rel):
                    continue
                cs.changes += analyze_python(service, rel, old_text, new_text, cs.notes)
            elif ext in {".yaml", ".yml", ".json"}:
                probe = _load(new_text or old_text)
                if is_openapi(rel, probe):
                    cs.changes += analyze_openapi(service, rel, old_text, new_text, cs.notes)
                else:
                    cs.changes += analyze_config(service, rel, old_text, new_text)
            elif ext == ".sql":
                cs.changes += analyze_sql(service, rel, old_text, new_text, fp.added_text(), cs.notes)
            elif ext in {".toml", ".ini", ".cfg", ".env", ".properties"} or PurePosixPath(rel).name.startswith(".env"):
                cs.changes += analyze_config(service, rel, old_text, new_text)
            elif ext in {".js", ".ts", ".tsx", ".jsx"}:
                cs.notes.append(f"{rel}: JavaScript/TypeScript parsing is not enabled yet – only the textual diff is shown (Python, OpenAPI, SQL and config are analysed).")
        except Exception as exc:  # one bad file must never sink the whole analysis
            cs.notes.append(f"{rel}: analysis skipped ({type(exc).__name__}: {exc}).")
    cs.changes = _merge(cs.changes)
    order = {"breaking": 0, "potentially_breaking": 1, "non_breaking": 2, "internal": 3}
    cs.changes.sort(key=lambda c: (order[c["severity"]], c["service"] or "", c["scope"]))
    for i, c in enumerate(cs.changes, 1):
        c["id"] = f"CH-{i}"
    return cs
