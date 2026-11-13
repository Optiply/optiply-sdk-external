"""Every sessionUuid the API takes points callers at a generated session."""
import unittest
from typing import Any

from optiply import params
from optiply.spec import default_spec_path, load_spec

GENERATE = "OrderEditorSessionServiceV2_generateSession"


def _body_session_paths(definitions: dict[str, Any], ref: str, depth: int = 0) -> list[str]:
    found: list[str] = []
    for name, meta in (definitions.get(ref) or {}).get("properties", {}).items():
        if name == "sessionUuid":
            found.append(name)
        nested = (meta.get("$ref") or (meta.get("items") or {}).get("$ref") or "").split("/")[-1]
        if nested and depth < 3:
            found += [f"{name}.{p}" for p in _body_session_paths(definitions, nested, depth + 1)]
    return found


class OrderEditorSessionContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        document = load_spec(default_spec_path()).document
        definitions = document["definitions"]
        cls.operations: dict[str, list[str]] = {}
        for path, methods in document["paths"].items():
            for item in methods.values():
                if not isinstance(item, dict) or "operationId" not in item:
                    continue
                places = []
                for param in item.get("parameters", []):
                    if param["in"] in ("path", "query") and param["name"] == "sessionUuid":
                        places.append(param["in"])
                    if param["in"] == "path" and param["name"] == "uuid" and "/session/" in path:
                        places.append("path (uuid)")
                    if param["in"] == "body":
                        ref = param["schema"].get("$ref", "").split("/")[-1]
                        places += [
                            "body" if p == "sessionUuid" else "body." + p.rsplit(".", 1)[0]
                            for p in _body_session_paths(definitions, ref)
                        ]
                cls.operations[item["operationId"]] = places

    def test_every_session_operation_has_a_contract(self):
        taking = {op for op, places in self.operations.items() if places}
        self.assertTrue(taking, "spec has no sessionUuid operations; the scan is broken")
        self.assertIn(GENERATE, self.operations)
        missing = taking - set(params.SESSION_BOUND_OPERATIONS)
        self.assertFalse(missing, f"sessionUuid operations without a session contract: {sorted(missing)}")

    def test_listed_operations_exist_and_name_where_the_session_goes(self):
        for op, bound in params.SESSION_BOUND_OPERATIONS.items():
            with self.subTest(op=op):
                self.assertIn(op, self.operations)
                self.assertIn(bound["in"], self.operations[op])

    def test_contract_reaches_describe_via_body_contract(self):
        for op in (GENERATE, *params.SESSION_BOUND_OPERATIONS):
            with self.subTest(op=op):
                contract = (params.body_contract(op) or {}).get("order_editor_session")
                self.assertIsInstance(contract, dict)
                text = str(contract)
                self.assertIn("generateSession", text)
                if op != GENERATE:
                    self.assertIn("Never hardcode", contract["rule"])

    def test_generated_contexts_match_the_spec_enum(self):
        context = params.ORDER_EDITOR_SESSION_CONTRACT["context_by_order_type"]
        self.assertEqual(set(context), {"MANUAL", "CONCEPT", "PROPOSED"})
        self.assertIn("buyOrderConceptUuid", context["CONCEPT"])

    def test_placeholder_verdict_no_longer_reads_as_proof(self):
        detail = params.LIVE_READ_VERDICTS[
            "ComposedAssemblyOrderService_findManualAssemblyAvailableProducts"
        ]["detail"]
        self.assertIn("does not validate", detail)


if __name__ == "__main__":
    unittest.main()
