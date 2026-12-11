"""reference/openapi.json is the SDK reference the help center renders.

It must be exactly what tools/export_reference.py produces from the current
spec and metadata (a stale file would document operations the SDK no longer
has), and it must describe every operation the client can call, with the risk
the client itself assigns.
"""

import importlib.util
import json
from pathlib import Path

from optiply import params as param_map
from optiply.spec import default_spec_path, load_spec

ROOT = Path(__file__).resolve().parents[1]


def load_exporter():
    spec = importlib.util.spec_from_file_location("export_reference", ROOT / "tools" / "export_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_reference_is_fresh():
    exporter = load_exporter()
    committed = (ROOT / "reference" / "openapi.json").read_text(encoding="utf-8")
    assert committed == exporter.render(), "stale: run python tools/export_reference.py --write"


def test_reference_covers_every_operation_with_the_sdk_risk_and_host():
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text(encoding="utf-8"))
    exported = {
        op["operationId"]: (method, path, op)
        for path, item in reference["paths"].items()
        for method, op in item.items()
    }
    sdk = load_spec(default_spec_path())
    assert set(exported) == {op.operation_id for op in sdk}
    for op in sdk:
        method, path, entry = exported[op.operation_id]
        assert (method, path) == (op.method.lower(), op.path)
        assert entry["tags"] == [op.service]
        assert entry["x-optiply-risk"] == op.risk
        assert entry["servers"] == [{"url": op.origin}]
    assert {tag["name"] for tag in reference["tags"]} == {op.service for op in sdk}


def test_schema_references_resolve():
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text(encoding="utf-8"))
    schemas = reference["components"]["schemas"]

    def refs(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "$ref":
                    yield value
                else:
                    yield from refs(value)
        elif isinstance(node, list):
            for item in node:
                yield from refs(item)

    for ref in refs(reference):
        assert ref.startswith("#/components/schemas/"), ref
        assert ref.split("/")[-1] in schemas, ref


def _operations(reference):
    for path, item in reference["paths"].items():
        for method, entry in item.items():
            yield path, method, entry


def test_reference_is_valid_openapi_31():
    validator = __import__("pytest").importorskip("openapi_spec_validator")
    validator.validate(json.loads((ROOT / "reference" / "openapi.json").read_text(encoding="utf-8")))


def test_conversion_keeps_every_swagger_parameter_and_body_shape():
    """Each Swagger 2.0 parameter keeps its location, requiredness and schema keywords."""
    exporter = load_exporter()
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text(encoding="utf-8"))
    sdk = load_spec(default_spec_path())
    exported = {entry["operationId"]: entry for _, _, entry in _operations(reference)}
    for op in sdk:
        raw, entry = sdk.raw_operation(op), exported[op.operation_id]
        by_key = {(p["in"], p["name"]): p for p in entry.get("parameters", [])}
        form = [p for p in raw.get("parameters", []) if p["in"] == "formData"]
        for param in raw.get("parameters", []):
            if param["in"] in ("body", "formData"):
                continue
            converted = by_key[(param["in"], param["name"])]
            if "x-optiply-set-by-sdk" not in converted and "x-optiply-fixed" not in converted:
                assert converted["required"] == bool(param.get("required") or param["in"] == "path"), (op.operation_id, param["name"])
            for key in ("type", "enum", "default", "pattern", "maxLength", "minimum", "maximum"):
                if key in param and not (key == param.get("exclusiveMinimum") or key == param.get("exclusiveMaximum")):
                    assert converted["schema"].get(key) == param[key], (op.operation_id, param["name"], key)
        body = entry.get("requestBody")
        if any(p["in"] == "body" for p in raw.get("parameters", [])):
            assert list(body["content"]) == list(raw.get("consumes") or ["application/json"]), op.operation_id
        elif form:
            schema = body["content"]["multipart/form-data"]["schema"]
            assert set(schema["properties"]) == {p["name"] for p in form}
            for p in form:
                if p.get("type") == "file":
                    assert schema["properties"][p["name"]] == {"type": "string", "format": "binary", **({"description": p["description"]} if p.get("description") else {})}
        else:
            assert body is None, op.operation_id
    # Swagger 2.0 boolean exclusive bounds become numeric ones.
    assert exporter.convert_schema({"minimum": 0, "exclusiveMinimum": True}) == {"exclusiveMinimum": 0}
    assert exporter.convert_schema({"type": "file"}) == {"type": "string", "format": "binary"}


def test_reference_states_what_the_client_enforces():
    """Sign-in per host, required body fields, SDK-set headers and fixed queries match client.py's rules."""
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text(encoding="utf-8"))
    sdk = load_spec(default_spec_path())
    exported = {entry["operationId"]: entry for _, _, entry in _operations(reference)}
    assert reference["security"] == [{"optiplySignIn": []}]
    for op in sdk:
        entry = exported[op.operation_id]
        # API credentials are never forwarded to the app host (OptiplyClient._tokens_for).
        if op.origin == "https://app.optiply.com":
            assert entry["security"] == [{"optiplyAppSignIn": []}], op.operation_id
        else:
            assert "security" not in entry, op.operation_id
        # OptiplyClient._check_body refuses a call missing exactly body_fields()["required"].
        fields = sdk.body_fields(op.body_ref)
        required = {f["name"] for f in fields["required"]}
        if param_map.query_data_contract([f["name"] for bucket in fields.values() for f in bucket]):
            assert entry["x-optiply-query-data"]["shape"] == param_map.QUERY_DATA_CONTRACT["shape"]
        else:
            assert "x-optiply-query-data" not in entry, op.operation_id
        assert set(entry.get("x-optiply-required-body-fields", [])) == required, op.operation_id
        if required:
            assert entry["requestBody"]["required"] is True, op.operation_id
        for param in entry.get("parameters", []):
            if param["in"] == "header" and param["name"] in ("X-User-UUID", "X-Webshop-UUID"):
                assert param["required"] and param["x-optiply-set-by-sdk"] and param["description"]
        for name, value in op.fixed_query:
            param = next(p for p in entry["parameters"] if p["in"] == "query" and p["name"] == name)
            assert param["required"] and param["x-optiply-fixed"] and str(param["schema"]["const"]).lower() == value
        assert entry.get("x-optiply-admin-gated", False) == (op.operation_id in param_map.ADMIN_GATED)
        assert entry.get("x-optiply-infrastructure-write", False) == bool(param_map.side_effects(op.operation_id)), op.operation_id
        raw = sdk.raw_operation(op)
        assert entry.get("x-optiply-sensitive-result") == raw.get("x-optiply-sensitive-result"), op.operation_id
        assert entry.get("x-optiply-exclusive-form-groups") == raw.get("x-optiply-exclusive-form-groups"), op.operation_id


def test_reference_is_written_for_the_public():
    """Every operation is named; internal audit wording and FE catalog labels stay out."""
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text(encoding="utf-8"))
    assert reference["info"]["x-optiply-verification-levels"] == param_map.VERIFICATION_LEVELS
    by_service: dict[str, list[str]] = {}
    for _, _, entry in _operations(reference):
        assert entry["summary"] and not entry["summary"].startswith("FE "), entry["operationId"]
        by_service.setdefault(entry["tags"][0], []).append(entry["summary"])
        assert "x-optiply-side-effects" not in entry, "audit wording is not published"
        assert entry["x-optiply-verification"] in reference["info"]["x-optiply-verification-levels"]
    for service, summaries in by_service.items():
        assert len(summaries) == len(set(summaries)), service
    for _, _, entry in _operations(reference):
        assert all(not response["description"].startswith("FE ") for response in entry["responses"].values())
