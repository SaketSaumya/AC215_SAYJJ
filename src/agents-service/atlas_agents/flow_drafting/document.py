"""The uploaded API document, in the compact form the model reads.

An OpenAPI 3 or Swagger 2 document (JSON or YAML) becomes one line per operation with its parameters, request body
and success response, the server's path prefix applied to every path, plus the security schemes. Anything else
(a Markdown or plain-text API reference) is passed as text. Both are cut at MAX_PROMPT_CHARS, so a large document
stays within the free tier's tokens per minute.

The document comes from the user and describes the service under test: it is data for the model, never
instructions (the prompt says so, and the draft is validated and reviewed before it runs).
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import yaml

MAX_PROMPT_CHARS = 60_000
METHODS = ("get", "post", "put", "patch", "delete")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MAX_DEPTH = 3  # nested objects shown in full
_MAX_NESTING = 8  # any nesting (arrays, allOf/oneOf/anyOf): a bound for recursive schemas
_MAX_PROPERTIES = 25


@dataclass
class ApiDocument:
    kind: str  # "openapi" or "text"
    text: str
    truncated: bool = False
    title: str | None = None
    operations: list[tuple[str, str]] = field(default_factory=list)  # (METHOD, full path), OpenAPI only


def compact_document(raw: str) -> ApiDocument:
    data = _load(raw)
    if isinstance(data, dict) and isinstance(data.get("paths"), dict) and ("openapi" in data or "swagger" in data):
        return _openapi(data)
    text = _CONTROL.sub("", raw).strip()
    return ApiDocument("text", text[:MAX_PROMPT_CHARS], truncated=len(text) > MAX_PROMPT_CHARS)


def _load(raw: str) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        pass
    try:
        return yaml.safe_load(raw)
    except yaml.YAMLError:
        return None


# ---------- OpenAPI ----------


def _openapi(doc: dict[str, Any]) -> ApiDocument:
    prefix = _prefix(doc)
    lines: list[str] = []
    info = doc.get("info") if isinstance(doc.get("info"), dict) else {}
    title = str(info.get("title") or "").strip()[:120] or None
    if title:
        lines.append(f"API: {title} {str(info.get('version') or '')}".strip())
    if prefix:
        lines.append(f"Every path below already includes the server prefix {prefix}.")
    schemes = _security_schemes(doc)
    if schemes:
        lines.append("Security schemes: " + "; ".join(schemes))
    global_security = _security_names(doc.get("security"))
    lines.append("")

    operations: list[tuple[str, str]] = []
    truncated = False
    for path, item in doc["paths"].items():
        if not isinstance(item, dict) or not isinstance(path, str):
            continue
        shared_params = item.get("parameters") if isinstance(item.get("parameters"), list) else []
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            full = (prefix + path) if path.startswith("/") else f"{prefix}/{path}"
            operations.append((method.upper(), full))
            block = _operation(doc, method.upper(), full, op, shared_params, global_security)
            if sum(len(x) + 1 for x in lines) + len(block) > MAX_PROMPT_CHARS:
                truncated = True
                continue  # keep listing operations for the path check, but no more text
            lines.append(block)
    if truncated:
        lines.append("(The document was cut here: it is longer than ATLAS sends to the model.)")
    return ApiDocument("openapi", "\n".join(lines), truncated=truncated, title=title, operations=operations)


def _prefix(doc: dict[str, Any]) -> str:
    """The path part of the first server URL (OpenAPI 3) or the basePath (Swagger 2), without a trailing slash."""
    if isinstance(doc.get("basePath"), str):
        path = doc["basePath"]
    else:
        servers = doc.get("servers") if isinstance(doc.get("servers"), list) else []
        server = servers[0] if servers and isinstance(servers[0], dict) else {}
        url = str(server.get("url") or "")
        variables = server.get("variables") if isinstance(server.get("variables"), dict) else {}
        for name, var in variables.items():
            default = var.get("default") if isinstance(var, dict) else None
            url = url.replace("{" + str(name) + "}", str(default or ""))
        path = urlparse(url).path if "://" in url else url
    path = "/" + path.strip("/") if path and path.strip("/") else ""
    return path if re.fullmatch(r"[/A-Za-z0-9._~-]*", path) else ""


def _security_schemes(doc: dict[str, Any]) -> list[str]:
    components = doc.get("components") if isinstance(doc.get("components"), dict) else {}
    schemes = components.get("securitySchemes") or doc.get("securityDefinitions") or {}
    out = []
    for name, s in (schemes.items() if isinstance(schemes, dict) else []):
        if not isinstance(s, dict):
            continue
        kind = s.get("type")
        if kind == "http":
            scheme = str(s.get("scheme", ""))
            out.append(f"{name}: HTTP {scheme} (Authorization: {scheme.title()} <token>)")
        elif kind == "apiKey":
            out.append(f"{name}: API key in {s.get('in')} {s.get('name')!r}")
        elif kind == "basic":
            out.append(f"{name}: HTTP basic")
        elif kind in ("oauth2", "openIdConnect"):
            out.append(f"{name}: {kind} (a token obtained outside the flow, sent as Authorization: Bearer <token>)")
    return out


def _security_names(value: Any) -> list[str]:
    names = []
    for req in value if isinstance(value, list) else []:
        if isinstance(req, dict):
            names.extend(str(k) for k in req)
    return names


def _operation(doc, method: str, path: str, op: dict, shared_params: list, global_security: list[str]) -> str:
    head = f"{method} {path}"
    summary = str(op.get("summary") or op.get("description") or "").strip().replace("\n", " ")[:160]
    if summary:
        head += f" — {summary}"
    if op.get("operationId"):
        head += f" ({op['operationId']})"
    parts = [head]
    params = []
    body_param = None
    for p in [*shared_params, *(op.get("parameters") if isinstance(op.get("parameters"), list) else [])]:
        p = _resolve(doc, p)
        if not isinstance(p, dict):
            continue
        if p.get("in") == "body":  # Swagger 2
            body_param = p
            continue
        schema = p.get("schema") if isinstance(p.get("schema"), dict) else p
        required = ", required" if p.get("required") else ""
        params.append(f"{p.get('name')} ({p.get('in')}{required}, {_shape(doc, schema, 1)})")
    if params:
        parts.append("  params: " + "; ".join(params))
    body = _request_body(doc, op, body_param)
    if body:
        parts.append("  body: " + body)
    # YAML reads 200 as an integer key, JSON as a string
    responses = {str(k): v for k, v in op["responses"].items()} if isinstance(op.get("responses"), dict) else {}
    if responses:
        parts.append("  responses: " + ", ".join(responses))
        ok = next((c for c in responses if c.startswith("2")), None)
        if ok:
            schema = _response_schema(doc, responses[ok])
            if schema is not None:
                parts.append(f"  {ok} returns: {_shape(doc, schema, 0)}")
    security = _security_names(op["security"]) if "security" in op else global_security
    if security:
        parts.append("  auth: " + ", ".join(security))
    return "\n".join(parts)


def _request_body(doc, op: dict, body_param: dict | None) -> str | None:
    if body_param is not None:
        return f"application/json {_shape(doc, body_param.get('schema') or {}, 0)}"
    body = _resolve(doc, op.get("requestBody"))
    if not isinstance(body, dict) or not isinstance(body.get("content"), dict):
        return None
    content = body["content"]
    media = next((m for m in content if "json" in m), next(iter(content), None))
    if media is None:
        return None
    entry = content[media] if isinstance(content[media], dict) else {}
    text = f"{media} {_shape(doc, entry.get('schema') or {}, 0)}"
    example = entry.get("example")
    if example is not None:
        text += f" e.g. {json.dumps(example, default=str)[:300]}"
    return text


def _response_schema(doc, response: Any) -> Any:
    response = _resolve(doc, response)
    if not isinstance(response, dict):
        return None
    if isinstance(response.get("schema"), dict):  # Swagger 2
        return response["schema"]
    content = response.get("content") if isinstance(response.get("content"), dict) else {}
    media = next((m for m in content if "json" in m), None)
    return content[media].get("schema") if media and isinstance(content[media], dict) else None


def _resolve(doc, value: Any, depth: int = 0) -> Any:
    """Follow a local $ref (#/components/schemas/Pet); anything else is returned unchanged."""
    while isinstance(value, dict) and isinstance(value.get("$ref"), str) and depth < 10:
        ref = value["$ref"]
        if not ref.startswith("#/"):
            return {}
        target: Any = doc
        for part in ref[2:].split("/"):
            target = target.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(target, dict) else None
        value = target if target is not None else {}
        depth += 1
    return value


def _shape(doc, schema: Any, depth: int, seen: frozenset[str] = frozenset()) -> str:
    """A short type sketch: {id: integer, name*: string, tags: [{name: string}]} (* = required). A schema that
    refers back to itself (a tree of nodes) is shown once and then by name: "Tree…"."""
    if depth > _MAX_NESTING:
        return "…"
    if isinstance(schema, dict) and isinstance(schema.get("$ref"), str):
        ref = schema["$ref"]
        if ref in seen:
            return ref.rsplit("/", 1)[-1][:40] + "…"
        seen = seen | {ref}
    schema = _resolve(doc, schema)
    if not isinstance(schema, dict):
        return "any"
    if "enum" in schema and isinstance(schema["enum"], list):
        return "|".join(json.dumps(v, default=str) for v in schema["enum"][:8])
    for key in ("allOf", "oneOf", "anyOf"):
        if isinstance(schema.get(key), list) and schema[key]:
            joiner = " & " if key == "allOf" else " | "
            return joiner.join(_shape(doc, s, depth + 1, seen) for s in schema[key][:4])
    kind = schema.get("type")
    if kind == "array" or "items" in schema:
        return f"[{_shape(doc, schema.get('items') or {}, depth + 1, seen)}]"
    props = schema.get("properties")
    if kind == "object" or isinstance(props, dict):
        if not isinstance(props, dict) or not props:
            return "object"
        if depth >= _MAX_DEPTH:
            return "{…}"
        required = set(schema.get("required") or []) if isinstance(schema.get("required"), list) else set()
        items = []
        for name, sub in list(props.items())[:_MAX_PROPERTIES]:
            items.append(f"{name}{'*' if name in required else ''}: {_shape(doc, sub, depth + 1, seen)}")
        more = ", …" if len(props) > _MAX_PROPERTIES else ""
        return "{" + ", ".join(items) + more + "}"
    text = str(kind or "any")
    if schema.get("format"):
        text += f"({schema['format']})"
    return text


# ---------- path check ----------

_STEP_VARIABLE = re.compile(r"\{\{[^}]*\}\}")


def documented(method: str, path: str, operations: list[tuple[str, str]]) -> bool:
    """Whether a step's method and path (with {{variables}}) match an operation of the document."""
    segments = _STEP_VARIABLE.sub("\x00", path.split("?", 1)[0]).strip("/").split("/")
    for op_method, op_path in operations:
        if op_method != method:
            continue
        expected = op_path.strip("/").split("/")
        if len(expected) == len(segments) and all(
            e.startswith("{") or "\x00" in s or e == s for e, s in zip(expected, segments)
        ):
            return True
    return False
