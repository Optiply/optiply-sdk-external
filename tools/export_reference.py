"""Export the SDK's operations as an OpenAPI 3.1 reference.

The help center (help.optiply.com/developers) renders the SDK reference from
this file, the way it renders the Public API from its own spec. It is derived
from the bundled Swagger 2.0 spec plus the SDK's own operation metadata (the
same definitions `optiply_describe_operation` uses: risk, verification,
identifiers, required body fields, headers the client sets), so the docs say
exactly what the SDK does. It is published: internal audit notes and the
the FE-catalog notes of Frontend_* operations are not exported.

    python tools/export_reference.py --write   # regenerate reference/openapi.json
    python tools/export_reference.py --check   # fail if it is stale

Run --write before `tools/sdk_update.py --write` (CLAUDE.md rule 2); the test
suite fails when the committed file is stale.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from optiply import params as param_map  # noqa: E402
from optiply.spec import load_spec  # noqa: E402

OUTPUT = ROOT / "reference" / "openapi.json"
SWAGGER = ROOT / "api_swagger.json"
API_ORIGIN = "https://api.optiply.com"
APP_ORIGIN = "https://app.optiply.com"
SCHEMA_KEYS = ("type", "format", "enum", "default", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
               "multipleOf", "minLength", "maxLength", "pattern", "minItems", "maxItems", "uniqueItems", "items")
# Names two operations of one service that would otherwise share a summary.
METHOD_VERBS = {"get": "Get", "post": "Send", "put": "Replace", "patch": "Update", "delete": "Delete"}
PARAMETER_KEYS = {"name", "in", "required", "description", "schema", *SCHEMA_KEYS}

# Headers the client sets itself (client.py): the caller never passes them.
SDK_HEADERS = {
    "X-User-UUID": ("user_uuid", "Set by the SDK from the client's `user_uuid` (required for this operation); you do not pass it."),
    "X-Webshop-UUID": ("webshop path parameter", "Set by the SDK from the webshop in the path; you do not pass it."),
}

# Which sign-ins reach which host (client.py _tokens_for): API credentials are
# never forwarded to the app host.
SECURITY_SCHEMES = {
    "optiplySignIn": {
        "type": "http", "scheme": "bearer",
        "description": "Your `optiply login` sign-in, `OPTIPLY_BEARER_TOKEN`, or service credentials. The SDK adds it for you.",
    },
    "optiplyAppSignIn": {
        "type": "http", "scheme": "bearer",
        "description": "Your `optiply login` sign-in or an explicit `app_bearer_token` only; API credentials are never sent to the app host.",
    },
}


def convert_schema(node: Any) -> Any:
    """Swagger 2.0 schema -> OpenAPI 3.1 (JSON Schema 2020-12) schema."""
    if isinstance(node, list):
        return [convert_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "$ref" and isinstance(value, str):
            out[key] = value.replace("#/definitions/", "#/components/schemas/")
        elif key in ("exclusiveMinimum", "exclusiveMaximum") and isinstance(value, bool):
            bound = "minimum" if key == "exclusiveMinimum" else "maximum"
            if value and bound in node:
                out[key] = node[bound]
        elif key == "type" and value == "file":
            out["type"] = "string"
            out["format"] = "binary"
        elif key in ("properties", "definitions") and isinstance(value, dict):
            out[key] = {name: convert_schema(child) for name, child in value.items()}
        else:
            out[key] = convert_schema(value)
    # A numeric exclusive bound replaces the inclusive one it came from.
    for exclusive, bound in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
        if exclusive in out and isinstance(node.get(exclusive), bool):
            out.pop(bound, None)
    return out


def parameter_schema(param: dict[str, Any]) -> dict[str, Any]:
    # A Swagger keyword this exporter does not translate (collectionFormat, …)
    # fails the export instead of silently dropping a constraint.
    unknown = {key for key in param if key not in PARAMETER_KEYS and not key.startswith("x-")}
    if unknown:
        raise ValueError(f"parameter {param.get('name')}: untranslated Swagger keys {sorted(unknown)}")
    if "schema" in param:
        return convert_schema(param["schema"])
    return convert_schema({key: param[key] for key in SCHEMA_KEYS if key in param}) or {"type": "string"}


def derived_summary(operation_id: str) -> str:
    """SupplierService_findAll -> Find all; Frontend_agents_v1_insightMute_post -> Insight mute."""
    parts = operation_id.split("_")[1:] or [operation_id]
    if operation_id.startswith("Frontend_"):
        parts = [part for part in parts if not re.fullmatch(r"v\d+|get|post|put|patch|delete", part)][-1:]
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", " ".join(parts))
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", spaced).replace("_", " ").lower().strip()
    return words[:1].upper() + words[1:]


def read_version() -> str:
    match = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    if not match:
        raise ValueError("pyproject.toml has no project version")
    return match.group(1)


def export() -> dict[str, Any]:
    swagger = json.loads(SWAGGER.read_text(encoding="utf-8"))
    spec = load_spec(SWAGGER)
    paths: dict[str, dict[str, Any]] = {}
    services: dict[str, int] = {}

    for op in sorted(spec, key=lambda o: (o.service, o.operation_id)):
        raw = spec.raw_operation(op)
        app_host = op.origin == APP_ORIGIN
        # Operations recorded from the web app's own calls (Frontend_*) carry
        # catalog notes, not prose: an "FE POST …" summary and FE-contract
        # descriptions. The bundled spec is a hash-pinned reviewed boundary, so
        # the public wording is set here instead.
        fe_catalog = op.operation_id.startswith("Frontend_")
        hints = {hint["spec_name"]: hint for hint in op.path_param_hints()}
        out: dict[str, Any] = {"operationId": op.operation_id, "tags": [op.service]}
        out["summary"] = raw["summary"] if raw.get("summary") and not fe_catalog else derived_summary(op.operation_id)
        if raw.get("description") and not fe_catalog:
            out["description"] = raw["description"]
        out["servers"] = [{"url": op.origin}]
        if app_host:
            out["security"] = [{"optiplyAppSignIn": []}]

        fixed = dict(op.fixed_query)
        parameters, body, form = [], None, []
        for param in raw.get("parameters", []):
            location, name = param.get("in"), param.get("name")
            if location == "body":
                body = param
                continue
            if location == "formData":
                form.append(param)
                continue
            converted: dict[str, Any] = {"name": name, "in": location,
                                         "required": bool(param.get("required") or location == "path"),
                                         "schema": parameter_schema(param)}
            description = param.get("description")
            if location == "path" and name in hints:
                hint = hints[name]
                description = hint["means"] or description
                if hint["identifies"]:
                    converted["x-optiply-identifies"] = hint["identifies"]
                converted["x-optiply-canonical-name"] = hint["name"]
                converted["x-optiply-id-kind"] = hint["id_kind"]
            if location == "header" and name in SDK_HEADERS:
                source, description = SDK_HEADERS[name]
                converted["required"] = True
                converted["x-optiply-set-by-sdk"] = source
            if location == "query" and name in fixed:
                value = json.loads(fixed[name]) if fixed[name] in ("true", "false") else fixed[name]
                converted["required"] = True
                converted["schema"] = {**converted["schema"], "const": value}
                converted["x-optiply-fixed"] = True
                description = f"The SDK always sends {fixed[name]} and refuses another value."
            if description:
                converted["description"] = description
            parameters.append(converted)
        if parameters:
            out["parameters"] = parameters

        body_fields = spec.body_fields(op.body_ref)
        # Exactly what OptiplyClient._check_body refuses a call without.
        required_fields = [field["name"] for field in body_fields["required"]]
        # The queryData.page contract is published beside it (x-optiply-query-data), not as an enforced field.
        query_data = param_map.query_data_contract([f["name"] for bucket in body_fields.values() for f in bucket])
        if body is not None:
            schema = convert_schema(body.get("schema", {}))
            media_types = list(raw.get("consumes") or ["application/json"])
            request: dict[str, Any] = {"required": bool(body.get("required") or required_fields),
                                       "content": {media: {"schema": schema} for media in media_types}}
            if body.get("description"):
                request["description"] = body["description"]
            out["requestBody"] = request
        elif form:
            properties = {p["name"]: {**parameter_schema(p), **({"description": p["description"]} if p.get("description") else {})} for p in form}
            required = [p["name"] for p in form if p.get("required")]
            schema = {"type": "object", "properties": properties}
            if required:
                schema["required"] = required
            out["requestBody"] = {"required": bool(required), "content": {"multipart/form-data": {"schema": schema}}}

        responses: dict[str, Any] = {}
        produces = (raw.get("produces") or ["application/json"])[0]
        for status, response in raw.get("responses", {}).items():
            text = response.get("description") or str(status)
            if fe_catalog:
                text = "The response the Optiply web app receives" + ("; its status code is not documented." if str(status) == "default" else ".")
            converted = {"description": text}
            if "schema" in response:
                converted["content"] = {produces: {"schema": convert_schema(response["schema"])}}
            responses[str(status)] = converted
        out["responses"] = responses or {"default": {"description": "Response"}}

        # The SDK's own facts about the operation.
        verification = param_map.verification(op.operation_id)
        out["x-optiply-risk"] = op.risk
        out["x-optiply-verification"] = verification
        out["x-optiply-needs-webshop"] = op.needs_webshop
        if required_fields:
            out["x-optiply-required-body-fields"] = required_fields
        if query_data:
            out["x-optiply-query-data"] = {"shape": query_data["shape"], "note": query_data["note"]}
        if param_map.side_effects(op.operation_id):
            # The audit's own wording names internal components; publish the fact
            # (its meaning is VERIFICATION_LEVELS["infrastructure-write"]).
            out["x-optiply-infrastructure-write"] = True
        for key, value in (("x-optiply-mcp-blocker", op.mcp_blocker),
                           ("x-optiply-transport-blocker", op.transport_blocker),
                           ("x-optiply-exclusive-form-groups", raw.get("x-optiply-exclusive-form-groups")),
                           ("x-optiply-sensitive-result", raw.get("x-optiply-sensitive-result")),
                           ("x-optiply-admin-gated", op.operation_id in param_map.ADMIN_GATED)):
            if value:
                out[key] = value
        if op.response_mode != "json":
            out["x-optiply-response-mode"] = op.response_mode
        legacy = param_map.legacy_note(op.operation_id)
        if legacy:
            out["x-optiply-prefer-instead"] = {"operationId": legacy["prefer"], "why": legacy["reason"]}
        stale = param_map.deprioritized(op.operation_id)
        if stale:
            out["x-optiply-deprioritized"] = stale

        paths.setdefault(op.path, {})[op.method.lower()] = out
        services[op.service] = services.get(op.service, 0) + 1

    # Two operations of one service with the same summary: name the method.
    for service in services:
        ops = [o for item in paths.values() for m, o in item.items() if o["tags"] == [service]]
        counts: dict[str, int] = {}
        for o in ops:
            counts[o["summary"]] = counts.get(o["summary"], 0) + 1
        for item in paths.values():
            for method, o in item.items():
                if o["tags"] == [service] and counts[o["summary"]] > 1:
                    o["summary"] = f"{METHOD_VERBS[method]} {o['summary'][:1].lower()}{o['summary'][1:]}"

    schemas = {name: convert_schema(schema) for name, schema in sorted(swagger.get("definitions", {}).items())}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Optiply Python SDK",
            "version": read_version(),
            "summary": "The operations of the Optiply Python SDK and MCP server.",
            "description": (
                "Every operation the Optiply Python SDK (optiply-sdk-external) can call, generated from the SDK itself. "
                "Call one with client.call(\"<operationId>\", path_params=..., query=..., body=...), with files=... for a "
                "multipart operation and client.stream(...) for a streaming one, or through the MCP server with optiply_call. "
                "x-optiply-risk says whether an operation changes business data (read, write, destructive); "
                "x-optiply-verification says how well that is established (info.x-optiply-verification-levels). "
                "Source: https://github.com/Optiply/optiply-sdk-external"
            ),
            "x-optiply-verification-levels": dict(param_map.VERIFICATION_LEVELS),
        },
        "servers": [{"url": API_ORIGIN}],
        "security": [{"optiplySignIn": []}],
        "tags": [{"name": name} for name in sorted(services)],
        "paths": dict(sorted(paths.items())),
        "components": {"securitySchemes": SECURITY_SCHEMES, "schemas": schemas},
    }


def render() -> str:
    return json.dumps(export(), indent=1, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    fresh = render()
    if args.write:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(fresh, encoding="utf-8")
        print(f"wrote {OUTPUT.relative_to(ROOT)} ({len(json.loads(fresh)['tags'])} services)")
        return 0
    current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
    if current != fresh:
        print(f"{OUTPUT.relative_to(ROOT)} is stale: run python tools/export_reference.py --write", file=sys.stderr)
        return 1
    print("reference up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
