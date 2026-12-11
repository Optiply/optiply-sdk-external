"""Export the SDK's operations as an OpenAPI 3.1 reference.

The help center (help.optiply.com/developers) renders the SDK reference from
this file, the way it renders the Public API from its own spec. It is derived
from the bundled Swagger 2.0 spec plus the SDK's own operation metadata (the
same definitions `optiply_describe_operation` uses: risk, verification,
identifiers, side effects), so the docs say exactly what the SDK does.

    python tools/export_reference.py --write   # regenerate reference/openapi.json
    python tools/export_reference.py --check   # fail if it is stale

Run --write before `tools/sdk_update.py --write` (CLAUDE.md rule 2); the test
suite fails when the committed file is stale.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from optiply import params as param_map  # noqa: E402
from optiply.spec import load_spec  # noqa: E402

OUTPUT = ROOT / "reference" / "openapi.json"
SWAGGER = ROOT / "api_swagger.json"
API_ORIGIN = "https://api.optiply.com"
SIMPLE_KEYS = ("type", "format", "enum", "default", "minimum", "maximum", "minLength", "maxLength", "pattern")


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
    schema = {key: param[key] for key in SIMPLE_KEYS if key in param}
    if "items" in param:
        schema["items"] = convert_schema(param["items"])
    return convert_schema(schema) or {"type": "string"}


def export() -> dict[str, Any]:
    swagger = json.loads(SWAGGER.read_text())
    spec = load_spec(SWAGGER)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    paths: dict[str, dict[str, Any]] = {}
    services: dict[str, int] = {}

    for op in sorted(spec, key=lambda o: (o.service, o.operation_id)):
        raw = spec.raw_operation(op)
        hints = {hint["spec_name"]: hint for hint in op.path_param_hints()}
        out: dict[str, Any] = {"operationId": op.operation_id, "tags": [op.service]}
        if raw.get("summary"):
            out["summary"] = raw["summary"]
        if raw.get("description"):
            out["description"] = raw["description"]
        out["servers"] = [{"url": op.origin}]

        parameters, body, form = [], None, []
        for param in raw.get("parameters", []):
            location = param.get("in")
            if location == "body":
                body = param
            elif location == "formData":
                form.append(param)
            else:
                description = param.get("description") or (hints.get(param["name"], {}).get("means") if location == "path" else None)
                converted = {"name": param["name"], "in": location, "required": bool(param.get("required") or location == "path"),
                             "schema": parameter_schema(param)}
                if description:
                    converted["description"] = description
                if location == "path" and param["name"] in hints:
                    hint = hints[param["name"]]
                    converted["x-optiply-identifies"] = hint["identifies"]
                    converted["x-optiply-canonical-name"] = hint["name"]
                parameters.append(converted)
        if parameters:
            out["parameters"] = parameters

        if body is not None:
            media = (raw.get("consumes") or ["application/json"])[0]
            request: dict[str, Any] = {"required": bool(body.get("required")), "content": {media: {"schema": convert_schema(body.get("schema", {}))}}}
            if body.get("description"):
                request["description"] = body["description"]
            out["requestBody"] = request
        elif form:
            properties = {p["name"]: {**parameter_schema(p), **({"description": p["description"]} if p.get("description") else {})} for p in form}
            required = [p["name"] for p in form if p.get("required")]
            schema: dict[str, Any] = {"type": "object", "properties": properties}
            if required:
                schema["required"] = required
            out["requestBody"] = {"required": bool(required), "content": {"multipart/form-data": {"schema": schema}}}

        responses: dict[str, Any] = {}
        produces = (raw.get("produces") or ["application/json"])[0]
        for status, response in raw.get("responses", {}).items():
            converted = {"description": response.get("description") or str(status)}
            if "schema" in response:
                converted["content"] = {produces: {"schema": convert_schema(response["schema"])}}
            responses[str(status)] = converted
        out["responses"] = responses or {"default": {"description": "Response"}}

        # The SDK's own facts about the operation.
        out["x-optiply-risk"] = op.risk
        out["x-optiply-verification"] = param_map.verification(op.operation_id)
        out["x-optiply-needs-webshop"] = op.needs_webshop
        for key, value in (("x-optiply-side-effects", param_map.side_effects(op.operation_id)),
                           ("x-optiply-mcp-blocker", op.mcp_blocker),
                           ("x-optiply-transport-blocker", op.transport_blocker)):
            if value:
                out[key] = value
        if op.response_mode != "json":
            out["x-optiply-response-mode"] = op.response_mode
        legacy = param_map.legacy_note(op.operation_id)
        if legacy:
            out["x-optiply-prefer-instead"] = {"operationId": legacy["prefer"], "why": legacy["reason"]}

        paths.setdefault(op.path, {})[op.method.lower()] = out
        services[op.service] = services.get(op.service, 0) + 1

    schemas = {name: convert_schema(schema) for name, schema in sorted(swagger.get("definitions", {}).items())}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Optiply Python SDK",
            "version": version,
            "summary": "The operations of the Optiply Python SDK and MCP server.",
            "description": ("Every operation the Optiply Python SDK (optiply-sdk-external) can call, generated from the "
                            "SDK itself. Call one with client.call(\"<operationId>\", ...) or, through the MCP server, "
                            "with optiply_call. Source: https://github.com/Optiply/optiply-sdk-external"),
        },
        "servers": [{"url": API_ORIGIN}],
        "security": [{"optiplySignIn": []}],
        "tags": [{"name": name} for name in sorted(services)],
        "paths": dict(sorted(paths.items())),
        "components": {
            "securitySchemes": {"optiplySignIn": {
                "type": "http", "scheme": "bearer",
                "description": "Your `optiply login` sign-in, or OPTIPLY_BEARER_TOKEN / service credentials. The SDK adds it for you.",
            }},
            "schemas": schemas,
        },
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
        OUTPUT.write_text(fresh)
        print(f"wrote {OUTPUT.relative_to(ROOT)} ({len(json.loads(fresh)['tags'])} services)")
        return 0
    current = OUTPUT.read_text() if OUTPUT.exists() else ""
    if current != fresh:
        print(f"{OUTPUT.relative_to(ROOT)} is stale: run python tools/export_reference.py --write", file=sys.stderr)
        return 1
    print("reference up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
