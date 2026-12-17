"""AST helpers shared by the dependency-discovery and change-detection engines.

Nothing here imports or executes the analysed code – it only parses it with the standard `ast` module.
"""
from __future__ import annotations

import ast
import hashlib
import re
from typing import Any, Iterator

HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}
PUBLISH_NAMES = {"publish", "publish_event", "emit_event", "produce", "send_event"}
SUBSCRIBE_NAMES = {"subscribe", "consume", "on_event", "subscriber", "listen"}
MODEL_BASES = {"BaseModel", "TypedDict", "SQLModel", "Schema"}
SKIP_PARAM_TYPES = {"Request", "Response", "BackgroundTasks", "WebSocket", "Session"}
ENV_MARK = "${ENV:%s}"


def safe_parse(src: str) -> ast.Module | None:
    try:
        return ast.parse(src)
    except (SyntaxError, ValueError):
        return None


def unparse(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - very defensive
        return None


def walk_no_nested(node: ast.AST) -> Iterator[ast.AST]:
    """Walk a function body without descending into nested functions / lambdas / classes."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        n = stack.pop()
        yield n
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(n))


# ----------------------------------------------------------------- string resolution
class StrResolver:
    """Best-effort static evaluation of string expressions (constants, f-strings, os.getenv defaults …).

    Unknown pieces become ``{}``; environment lookups without a default become ``${ENV:NAME}`` markers so the
    caller can still map `PAYMENT_SERVICE_URL` to the `payment-service` service.
    """

    def __init__(self, tree: ast.Module):
        self.names: dict[str, str] = {}
        # two passes so constants defined later can feed earlier f-strings
        for _ in range(2):
            for node in tree.body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    val = self.eval(node.value)
                    if val is not None:
                        self.names[node.targets[0].id] = val
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                    val = self.eval(node.value)
                    if val is not None:
                        self.names[node.target.id] = val

    def eval(self, node: ast.AST | None) -> str | None:
        if node is None:
            return None
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, str) else None
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    parts.append(str(v.value))
                elif isinstance(v, ast.FormattedValue):
                    parts.append(self.eval(v.value) or "{}")
            return "".join(parts)
        if isinstance(node, ast.Name):
            return self.names.get(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.eval(node.left), self.eval(node.right)
            if left is None and right is None:
                return None
            return (left or "{}") + (right or "{}")
        if isinstance(node, ast.Call):
            f = node.func
            fname = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if fname in {"getenv", "get"} and self._is_environ(f) and node.args:
                if len(node.args) > 1:
                    default = self.eval(node.args[1])
                    if default is not None:
                        return default
                key = self.eval(node.args[0])
                return ENV_MARK % key if key else None
        if isinstance(node, ast.Subscript) and self._is_environ(node.value):
            key = self.eval(node.slice)
            return ENV_MARK % key if key else None
        return None

    @staticmethod
    def _is_environ(f: ast.AST) -> bool:
        if isinstance(f, ast.Name):
            return f.id in {"getenv", "environ"}
        if isinstance(f, ast.Attribute):
            if f.attr in {"getenv", "environ"}:
                return True
            return isinstance(f.value, ast.Attribute) and f.value.attr == "environ" or (
                isinstance(f.value, ast.Name) and f.value.id == "environ"
            )
        return False


def string_constants(tree: ast.AST) -> Iterator[tuple[str, int]]:
    """Yield (string, lineno) for every string literal – f-strings are yielded as their constant parts joined."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n.value, n.lineno
        elif isinstance(n, ast.JoinedStr):
            text = "".join(str(v.value) if isinstance(v, ast.Constant) else "{}" for v in n.values)
            yield text, n.lineno


# ----------------------------------------------------------------- contract extraction
def _call_name(call: ast.Call) -> str:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


def _base_names(cls: ast.ClassDef) -> list[str]:
    names = []
    for b in cls.bases:
        if isinstance(b, ast.Name):
            names.append(b.id)
        elif isinstance(b, ast.Attribute):
            names.append(b.attr)
    return names


def _has_default_marker(value: ast.AST | None) -> bool:
    """True when a model field has a default. `Field(...)` / `Field()` without default= means required."""
    if value is None:
        return False
    if isinstance(value, ast.Call) and _call_name(value) == "Field":
        if value.args:
            return not (isinstance(value.args[0], ast.Constant) and value.args[0].value is Ellipsis)
        return any(k.arg in {"default", "default_factory"} for k in value.keywords)
    if isinstance(value, ast.Constant) and value.value is Ellipsis:
        return False
    return True


def extract_models(tree: ast.Module) -> dict[str, dict[str, Any]]:
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    models: dict[str, dict[str, Any]] = {}

    def is_model(cls: ast.ClassDef, seen: set[str]) -> bool:
        if any(b in MODEL_BASES for b in _base_names(cls)):
            return True
        if any(_call_name(d) == "dataclass" if isinstance(d, ast.Call) else (isinstance(d, ast.Name) and d.id == "dataclass") for d in cls.decorator_list):
            return True
        return any(b in classes and b not in seen and is_model(classes[b], seen | {cls.name}) for b in _base_names(cls))

    def fields_of(cls: ast.ClassDef, seen: set[str]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for b in _base_names(cls):
            if b in classes and b not in seen:
                out.update(fields_of(classes[b], seen | {cls.name}))
        for stmt in cls.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                out[stmt.target.id] = {
                    "type": unparse(stmt.annotation),
                    "required": not _has_default_marker(stmt.value),
                    "line": stmt.lineno,
                }
        return out

    for name, cls in classes.items():
        if is_model(cls, set()):
            models[name] = {"fields": fields_of(cls, set()), "line": cls.lineno}
    return models


def _route_info(fn: ast.FunctionDef | ast.AsyncFunctionDef, routers: dict[str, str]) -> list[tuple[str, str, dict[str, Any]]]:
    """Return [(METHOD, path, decorator-kwargs)] for every route decorator on ``fn``."""
    found = []
    for d in fn.decorator_list:
        if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)):
            continue
        attr = d.func.attr
        if not d.args or not (isinstance(d.args[0], ast.Constant) and isinstance(d.args[0].value, str)):
            continue
        prefix = ""
        if isinstance(d.func.value, ast.Name):
            prefix = routers.get(d.func.value.id, "")
        path = prefix + d.args[0].value
        kws = {k.arg: k.value for k in d.keywords if k.arg}
        if attr in HTTP_VERBS:
            found.append((attr.upper(), path, kws))
        elif attr == "route":  # Flask style
            methods = ["GET"]
            m = kws.get("methods")
            if isinstance(m, (ast.List, ast.Tuple)):
                methods = [e.value.upper() for e in m.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)] or methods
            for meth in methods:
                found.append((meth, path, kws))
    return found


def _params(fn: ast.FunctionDef | ast.AsyncFunctionDef, models: dict, path: str | None) -> list[dict[str, Any]]:
    a = fn.args
    positional = a.posonlyargs + a.args
    defaults: list[ast.AST | None] = [None] * (len(positional) - len(a.defaults)) + list(a.defaults)
    items = list(zip(positional, defaults)) + list(zip(a.kwonlyargs, a.kw_defaults))
    path_params = set(re.findall(r"\{(\w+)", path or ""))
    out = []
    for arg, default in items:
        if arg.arg in {"self", "cls"}:
            continue
        ann = unparse(arg.annotation)
        ann_root = re.split(r"[\[\s|]", ann or "")[0] if ann else ""
        if ann_root in SKIP_PARAM_TYPES:
            continue
        if isinstance(default, ast.Call) and _call_name(default) in {"Depends", "Security"}:
            continue
        if arg.arg in path_params:
            kind = "path"
        elif ann_root in models:
            kind = "body"
        else:
            kind = "query"
        out.append({"name": arg.arg, "type": ann, "required": default is None, "kind": kind})
    if a.vararg is not None or a.kwarg is not None:
        pass
    return out


def extract_contract(src: str) -> dict[str, Any] | None:
    """Static view of a Python module's externally visible contract. Returns None if it cannot be parsed."""
    tree = safe_parse(src)
    if tree is None:
        return None
    models = extract_models(tree)

    routers: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call):
            if _call_name(node.value) == "APIRouter":
                prefix = next((k.value.value for k in node.value.keywords if k.arg == "prefix" and isinstance(k.value, ast.Constant)), "")
                routers[node.targets[0].id] = prefix

    local_dicts: dict[str, ast.Dict] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Dict):
            local_dicts[node.targets[0].id] = node.value

    def dict_keys(d: ast.Dict) -> dict[str, dict[str, Any]]:
        return {
            k.value: {"type": None, "required": True, "value": unparse(v), "line": k.lineno}
            for k, v in zip(d.keys, d.values)
            if isinstance(k, ast.Constant) and isinstance(k.value, str)
        }

    routes: dict[str, dict[str, Any]] = {}
    functions: dict[str, dict[str, Any]] = {}
    route_funcs: set[ast.AST] = set()

    def visit_function(fn, qualname: str):
        body_hash = hashlib.md5(ast.dump(fn, include_attributes=False).encode()).hexdigest()
        rinfos = _route_info(fn, routers)
        ret_fields: dict[str, dict[str, Any]] = {}
        ret_models: list[str] = []
        for n in walk_no_nested(fn):
            if isinstance(n, ast.Return) and n.value is not None:
                v = n.value
                if isinstance(v, ast.Dict):
                    for k, meta in dict_keys(v).items():
                        ret_fields.setdefault(k, meta)
                elif isinstance(v, ast.Name) and v.id in local_dicts:
                    for k, meta in dict_keys(local_dicts[v.id]).items():
                        ret_fields.setdefault(k, meta)
                elif isinstance(v, ast.Call) and _call_name(v) in models:
                    ret_models.append(_call_name(v))
                elif isinstance(v, ast.Call) and _call_name(v) == "dict":
                    for kw in v.keywords:
                        if kw.arg:
                            ret_fields.setdefault(kw.arg, {"type": None, "required": True, "value": unparse(kw.value), "line": kw.value.lineno})
        for method, path, kws in rinfos:
            route_funcs.add(fn)
            rm = kws.get("response_model")
            rm_name = None
            if rm is not None:
                for n in ast.walk(rm):
                    if isinstance(n, ast.Name) and n.id in models:
                        rm_name = n.id
                        break
            if rm_name:
                resp = {k: dict(v) for k, v in models[rm_name]["fields"].items()}
            elif len(set(ret_models)) == 1:
                rm_name = ret_models[0]
                resp = {k: dict(v) for k, v in models[rm_name]["fields"].items()}
            else:
                resp = {k: dict(v) for k, v in ret_fields.items()}
            params = _params(fn, models, path)
            body_models = [p["type"] for p in params if p["kind"] == "body"]
            req_fields: dict[str, dict[str, Any]] = {}
            for bm in body_models:
                root = re.split(r"[\[\s|]", bm or "")[0]
                if root in models:
                    req_fields.update({k: dict(v) for k, v in models[root]["fields"].items()})
            routes[f"{method} {path}"] = {
                "function": qualname,
                "line": fn.lineno,
                "hash": body_hash,
                "response_model": rm_name,
                "response_fields": resp,
                "params": params,
                "request_fields": req_fields,
            }
        if not rinfos:
            functions[qualname] = {
                "line": fn.lineno,
                "hash": body_hash,
                "public": not fn.name.startswith("_"),
                "params": _params(fn, models, None),
                "returns": unparse(fn.returns),
                "return_fields": ret_fields,
            }

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            visit_function(node, node.name)
        elif isinstance(node, ast.ClassDef) and node.name not in models:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    visit_function(item, f"{node.name}.{item.name}")

    events: dict[str, dict[str, Any]] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _call_name(n) in PUBLISH_NAMES and n.args:
            first = n.args[0]
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                continue
            payload = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg in {"payload", "data", "message", "event", "body"}), None)
            fields: dict[str, dict[str, Any]] = {}
            if isinstance(payload, ast.Dict):
                fields = dict_keys(payload)
            elif isinstance(payload, ast.Name) and payload.id in local_dicts:
                fields = dict_keys(local_dicts[payload.id])
            elif isinstance(payload, ast.Call) and _call_name(payload) in models:
                fields = {k: dict(v) for k, v in models[_call_name(payload)]["fields"].items()}
            events[first.value] = {"fields": fields, "line": n.lineno}

    return {"models": models, "routes": routes, "functions": functions, "events": events}
