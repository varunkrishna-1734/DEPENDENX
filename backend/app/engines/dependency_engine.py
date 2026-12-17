"""Dependency Discovery Engine.

Finds which microservice talks to which one using:
  1. HTTP calls in source code (requests / httpx, incl. `base_url` clients)
  2. OpenAPI specifications and FastAPI/Flask routes (provider side)
  3. Service configuration (`service.yaml`: depends_on, publishes, subscribes, owns_tables)
  4. Message-broker topics (publish / subscribe calls)
  5. Database access declarations (CREATE TABLE ownership + SQL strings in other services)

Edge direction: *consumer → provider* (the consumer depends on the provider).
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any

import networkx as nx
import yaml

from .. import config
from ..utils.pyparse import (
    HTTP_VERBS,
    PUBLISH_NAMES,
    SUBSCRIBE_NAMES,
    StrResolver,
    _call_name,
    extract_contract,
    safe_parse,
    string_constants,
)

SERVICE_MARKERS = {
    "service.yaml", "service.yml", "openapi.yaml", "openapi.yml", "openapi.json",
    "Dockerfile", "requirements.txt", "main.py", "app.py", "package.json", "pyproject.toml",
}
NON_SERVICE_DIRS = {"docs", "scripts", "scenarios", "tests", "test", "shared", "libs", "common", "infra", "deploy", "k8s", "charts"}
ENV_RE = re.compile(r"\$\{ENV:([^}]+)\}")
URL_HOST_RE = re.compile(r"(?:^|//)([A-Za-z0-9_.\-]+)(?::(\d+))?(?=/|$|\?)")
SQL_WORD = re.compile(r"\b(select|insert|update|delete)\b", re.I)
SQL_TABLE = re.compile(r"\b(?:from|join|into|update)\s+([A-Za-z_][\w.]*)", re.I)
CREATE_TABLE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([A-Za-z_][\w.]*)", re.I)


def display_name(service_id: str) -> str:
    base = service_id[:-8] if service_id.endswith("-service") else service_id
    return " ".join(w.capitalize() for w in re.split(r"[-_]", base)) + " Service"


def is_test_file(rel: str) -> bool:
    p = PurePosixPath(rel)
    return (
        any(part in {"tests", "test", "__tests__"} for part in p.parts[:-1])
        or p.name.startswith("test_")
        or p.name.endswith(("_test.py", ".test.ts", ".test.js", ".spec.ts", ".spec.js"))
        or p.name == "conftest.py"
    )


def norm_path(path: str) -> str:
    path = path.split("?")[0].split("#")[0]
    path = re.sub(r"\{[^}]*\}", "{}", path)
    path = re.sub(r"/:[A-Za-z_]\w*", "/{}", path)
    if len(path) > 1:
        path = path.rstrip("/")
    return path or "/"


def norm_endpoint(method: str, path: str) -> str:
    return f"{method.upper()} {norm_path(path)}"


@dataclass
class Contract:
    type: str  # http | event | db | config
    key: str
    file: str | None = None
    line: int | None = None
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"type": self.type, "key": self.key, "file": self.file, "line": self.line, "detail": self.detail}


@dataclass
class Edge:
    source: str  # consumer
    target: str  # provider
    contracts: list[Contract] = field(default_factory=list)

    @property
    def kinds(self) -> list[str]:
        order = ["http", "event", "db", "config"]
        present = {c.type for c in self.contracts}
        return [k for k in order if k in present]

    def add(self, c: Contract) -> None:
        if not any((x.type, x.key, x.file, x.line) == (c.type, c.key, c.file, c.line) for x in self.contracts):
            self.contracts.append(c)


@dataclass
class Service:
    id: str
    name: str
    path: str  # relative to repo root
    files: list[str] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    port: int | None = None
    critical: bool = False
    aliases: set[str] = field(default_factory=set)
    owns_tables: set[str] = field(default_factory=set)
    endpoints: set[str] = field(default_factory=set)

    @property
    def source_files(self) -> list[str]:
        return [f for f in self.files if not is_test_file(f)]

    @property
    def test_files(self) -> list[str]:
        return [f for f in self.files if is_test_file(f)]


@dataclass
class DependencyModel:
    root: Path
    services: dict[str, Service]
    edges: dict[tuple[str, str], Edge]
    graph: nx.DiGraph
    warnings: list[str] = field(default_factory=list)

    def read(self, rel: str) -> str:
        return _read(self.root, rel)


@lru_cache(maxsize=4096)
def _read_cached(root: str, rel: str) -> str:
    try:
        return (Path(root) / rel).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _read(root: Path, rel: str) -> str:
    return _read_cached(str(root), rel)


def snippet(text: str, lineno: int | None) -> str:
    if not lineno:
        return ""
    lines = text.split("\n")
    return lines[lineno - 1].strip()[:200] if 0 < lineno <= len(lines) else ""


# ----------------------------------------------------------------------- services
def discover_services(root: Path) -> dict[str, Service]:
    services: dict[str, Service] = {}
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or d.name in config.IGNORED_DIRS or d.name in NON_SERVICE_DIRS:
            continue
        files = sorted(p.relative_to(root).as_posix() for p in d.rglob("*") if p.is_file() and not p.is_symlink())
        files = [f for f in files if not any(part in config.IGNORED_DIRS for part in PurePosixPath(f).parts)]
        has_marker = any(p.name in SERVICE_MARKERS for p in d.iterdir() if p.is_file())
        has_py = any(f.endswith(".py") and not is_test_file(f) for f in files)
        if not (has_marker or has_py):
            continue
        cfg: dict[str, Any] = {}
        for cname in ("service.yaml", "service.yml"):
            cp = d / cname
            if cp.is_file():
                try:
                    loaded = yaml.safe_load(cp.read_text(encoding="utf-8", errors="replace"))
                    cfg = loaded if isinstance(loaded, dict) else {}
                except yaml.YAMLError:
                    cfg = {}
                break
        svc = Service(id=d.name, name=display_name(d.name), path=d.name, files=files, config=cfg)
        try:
            svc.port = int(cfg["port"]) if cfg.get("port") is not None else None
        except (TypeError, ValueError):
            svc.port = None
        svc.critical = bool(cfg.get("critical", False))
        svc.aliases = {d.name.lower(), d.name.lower().replace("_", "-")}
        if isinstance(cfg.get("name"), str):
            svc.aliases.add(cfg["name"].lower())
        owns = cfg.get("owns_tables") or []
        if isinstance(owns, list):
            svc.owns_tables |= {str(t).lower() for t in owns}
        services[d.name] = svc
    return services


def _match_service(text: str, services: dict[str, Service], self_id: str) -> tuple[str, str] | None:
    """Map a URL-ish string to (provider service id, normalised path)."""
    m = ENV_RE.search(text)
    if m:
        norm = re.sub(r"(_url|_host|_base_url|_endpoint|_uri|_addr|_address)$", "", m.group(1).lower()).replace("_", "-")
        for sid in services:
            if norm == sid or norm == (sid[:-8] if sid.endswith("-service") else sid):
                return (None, "") if sid == self_id else (sid, norm_path(text[m.end():] or "/"))
        return None
    if "://" not in text and not any(text.lower().startswith(a) for s in services.values() for a in s.aliases):
        return None
    hm = URL_HOST_RE.search(text)
    if not hm:
        return None
    host, port = hm.group(1).lower(), hm.group(2)
    target = None
    for sid, s in services.items():
        if host in s.aliases:
            target = sid
            break
    if target is None and host in {"localhost", "127.0.0.1", "0.0.0.0"} and port:
        target = next((sid for sid, s in services.items() if s.port == int(port)), None)
    if target is None or target == self_id:
        return None
    return target, norm_path(text[hm.end():] or "/")


# ----------------------------------------------------------------------- discovery
def build_graph(root: Path) -> DependencyModel:
    services = discover_services(root)
    model = DependencyModel(root=root, services=services, edges={}, graph=nx.DiGraph())
    for sid, s in services.items():
        model.graph.add_node(sid, name=s.name, port=s.port, critical=s.critical)

    def edge(src: str, tgt: str) -> Edge:
        e = model.edges.get((src, tgt))
        if e is None:
            e = model.edges[(src, tgt)] = Edge(src, tgt)
        return e

    # --- provider side: endpoints (routes + OpenAPI) and owned tables
    for sid, s in services.items():
        for rel in s.source_files:
            if rel.endswith(".py"):
                c = extract_contract(_read(root, rel))
                if c:
                    for key in c["routes"]:
                        meth, path = key.split(" ", 1)
                        s.endpoints.add(norm_endpoint(meth, path))
            elif rel.endswith(".sql"):
                for t in CREATE_TABLE.findall(_read(root, rel)):
                    s.owns_tables.add(t.split(".")[-1].lower())
            elif PurePosixPath(rel).name.startswith(("openapi", "swagger")) and rel.endswith((".yaml", ".yml", ".json")):
                spec = _load_spec(_read(root, rel))
                for p, ops in (spec.get("paths") or {}).items():
                    if isinstance(ops, dict):
                        for meth in ops:
                            if meth.lower() in HTTP_VERBS:
                                s.endpoints.add(norm_endpoint(meth, p))
    table_owner: dict[str, str] = {}
    for sid, s in services.items():
        for t in s.owns_tables:
            table_owner.setdefault(t, sid)

    publishers: dict[str, list[tuple[str, str | None, int | None]]] = {}
    subscribers: dict[str, list[tuple[str, str | None, int | None]]] = {}

    # --- consumer side
    for sid, s in services.items():
        for rel in s.source_files:
            if not rel.endswith(".py"):
                continue
            src = _read(root, rel)
            tree = safe_parse(src)
            if tree is None:
                model.warnings.append(f"Could not parse {rel}; skipped for dependency discovery.")
                continue
            resolver = StrResolver(tree)

            clients: dict[str, str] = {}
            for n in ast.walk(tree):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call):
                    if _call_name(n.value) in {"Client", "AsyncClient", "Session"}:
                        base = next((resolver.eval(k.value) for k in n.value.keywords if k.arg == "base_url"), None)
                        if base:
                            clients[n.targets[0].id] = base

            for n in ast.walk(tree):
                if isinstance(n, ast.Call):
                    name = _call_name(n)
                    # ---- HTTP
                    if name in HTTP_VERBS or name == "request":
                        method = name.upper()
                        url_node = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "url"), None)
                        if name == "request":
                            if len(n.args) > 1 and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                                method, url_node = n.args[0].value.upper(), n.args[1]
                            else:
                                continue
                        url = resolver.eval(url_node)
                        if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id in clients:
                            url = clients[n.func.value.id].rstrip("/") + (url if (url or "").startswith("/") else "/" + (url or ""))
                        if url:
                            hit = _match_service(url, services, sid)
                            if hit and hit[0]:
                                tgt, path = hit
                                key = norm_endpoint(method, path)
                                declared = key in services[tgt].endpoints
                                edge(sid, tgt).add(Contract(
                                    "http", key, rel, n.lineno,
                                    f"{sid} calls {key}" + (" (declared in provider)" if declared else " (not found in provider spec)"),
                                ))
                    # ---- events
                    if name in PUBLISH_NAMES and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                        publishers.setdefault(n.args[0].value, []).append((sid, rel, n.lineno))
                    if name in SUBSCRIBE_NAMES and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                        subscribers.setdefault(n.args[0].value, []).append((sid, rel, n.lineno))

            # ---- database access (SQL strings touching a table another service owns)
            for text, lineno in string_constants(tree):
                if not SQL_WORD.search(text):
                    continue
                for t in SQL_TABLE.findall(text):
                    t = t.split(".")[-1].lower()
                    owner = table_owner.get(t)
                    if owner and owner != sid:
                        edge(sid, owner).add(Contract("db", f"table:{t}", rel, lineno, f"{sid} runs SQL against table '{t}' owned by {owner}"))

    # --- configuration declarations
    for sid, s in services.items():
        cfg_rel = next((f for f in s.files if PurePosixPath(f).name in {"service.yaml", "service.yml"}), None)
        cfg_text = _read(root, cfg_rel) if cfg_rel else ""

        def cfg_line(token: str) -> int | None:
            for i, l in enumerate(cfg_text.split("\n"), 1):
                if token in l:
                    return i
            return None

        for t in _as_list(s.config.get("publishes")):
            publishers.setdefault(t, []).append((sid, cfg_rel, cfg_line(t)))
        for t in _as_list(s.config.get("subscribes")):
            subscribers.setdefault(t, []).append((sid, cfg_rel, cfg_line(t)))
        for dep in _as_list(s.config.get("depends_on")):
            if dep in services and dep != sid:
                edge(sid, dep).add(Contract("config", "depends_on", cfg_rel, cfg_line(dep), f"{sid} declares depends_on: {dep}"))

    for topic, subs in subscribers.items():
        for (psid, _pf, _pl) in publishers.get(topic, []):
            for (ssid, sf, sl) in subs:
                if ssid != psid and sf and sf.endswith(".py"):
                    edge(ssid, psid).add(Contract("event", f"topic:{topic}", sf, sl, f"{ssid} subscribes to '{topic}' published by {psid}"))
                elif ssid != psid:
                    edge(ssid, psid).add(Contract("config", f"topic:{topic}", sf, sl, f"{ssid} declares subscription to '{topic}'"))

    for (src, tgt), e in model.edges.items():
        model.graph.add_edge(src, tgt, kinds=e.kinds, contracts=[c.as_dict() for c in e.contracts])
    return model


def _as_list(v: Any) -> list[str]:
    return [str(x) for x in v] if isinstance(v, list) else []


def _load_spec(text: str) -> dict[str, Any]:
    try:
        data = yaml.safe_load(text)  # YAML is a superset of JSON
        return data if isinstance(data, dict) else {}
    except yaml.YAMLError:
        return {}
