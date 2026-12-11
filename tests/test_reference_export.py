"""reference/openapi.json is the SDK reference the help center renders.

It must be exactly what tools/export_reference.py produces from the current
spec and metadata (a stale file would document operations the SDK no longer
has), and it must describe every operation the client can call, with the risk
the client itself assigns.
"""

import importlib.util
import json
from pathlib import Path

from optiply.spec import default_spec_path, load_spec

ROOT = Path(__file__).resolve().parents[1]


def load_exporter():
    spec = importlib.util.spec_from_file_location("export_reference", ROOT / "tools" / "export_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_reference_is_fresh():
    exporter = load_exporter()
    committed = (ROOT / "reference" / "openapi.json").read_text()
    assert committed == exporter.render(), "stale: run python tools/export_reference.py --write"


def test_reference_covers_every_operation_with_the_sdk_risk_and_host():
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text())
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
    reference = json.loads((ROOT / "reference" / "openapi.json").read_text())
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
