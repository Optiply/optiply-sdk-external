"""Search sees request field names and splits camelCase (optiply-agent trace
audit 2026-10-10..17: "predecessor" missed WebshopProductService_update, so the
agent told a customer product replacement does not exist)."""

from __future__ import annotations

import unittest
from pathlib import Path

from optiply.spec import Spec, load_spec

SPEC = Path(__file__).resolve().parent.parent / "api_swagger.json"


def _ids(results):
    return [op.operation_id for op in results]


class RealSpecSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load_spec(SPEC)

    def test_body_field_finds_the_update_that_carries_it(self):
        results = self.spec.search("predecessor", limit=10)
        self.assertIn("WebshopProductService_update", _ids(results))
        update = next(op for op in results if op.operation_id == "WebshopProductService_update")
        self.assertIn("predecessorUuid", update.matched_fields)
        self.assertIn("combinePredecessorStock", update.matched_fields)
        self.assertEqual(update.brief()["matched_fields"], list(update.matched_fields))

    def test_exact_camelcase_field_name_is_found(self):
        self.assertIn("WebshopProductService_update", _ids(self.spec.search("predecessorUuid", limit=5)))
        self.assertIn(
            "WebshopProductService_update", _ids(self.spec.search("combinePredecessorStock", limit=5))
        )

    def test_common_word_does_not_bury_a_rare_field_match(self):
        # 2026-10-16 Proforto: the agent searched "link predecessor". "link"
        # names 12 operations, "predecessor" 3; only rarity ranks the writes up.
        for query in ("link predecessor", "bulk link predecessors"):
            with self.subTest(query=query):
                top = _ids(self.spec.search(query, limit=5))
                self.assertIn("WebshopProductService_update", top)
                self.assertIn("WebshopProductService_multipleUpdate", top)

    def test_camelcase_query_is_split(self):
        self.assertIn("SupplierService_update", _ids(self.spec.search("updateSupplier", limit=10)))

    def test_id_matches_still_rank_first_and_carry_no_field_hint(self):
        results = self.spec.search("predecessor", limit=10)
        self.assertEqual(results[0].operation_id, "WebshopProductService_findProductAvailablePredecessors")
        self.assertNotIn("matched_fields", results[0].brief())
        self.assertTrue(
            self.spec.search("buy order concept", limit=1)[0].operation_id.startswith("BuyOrderConcept")
        )

    def test_search_hit_still_equals_the_registry_entry(self):
        update = next(op for op in self.spec.search("predecessor") if op.matched_fields)
        self.assertEqual(update, self.spec.get(update.operation_id))
        self.assertEqual(hash(update), hash(self.spec.get(update.operation_id)))
        self.assertEqual(self.spec.get(update.operation_id).matched_fields, ())

    def test_empty_query(self):
        self.assertEqual(self.spec.search("  --  "), [])


def _document(body_props: dict, extra_defs: dict | None = None) -> dict:
    return {
        "paths": {
            "/api/things/v1/{webshopUuid}/thing/{uuid}": {
                "patch": {
                    "operationId": "ThingApi_update",
                    "tags": ["ThingApi"],
                    "parameters": [
                        {"name": "webshopUuid", "in": "path", "required": True, "type": "string"},
                        {"name": "uuid", "in": "path", "required": True, "type": "string"},
                        {"name": "body", "in": "body", "required": True,
                         "schema": {"$ref": "#/definitions/ThingBody"}},
                    ],
                    "responses": {"200": {}},
                }
            },
            "/api/things/v1/{webshopUuid}/things": {
                "get": {
                    "operationId": "ThingApi_findAll",
                    "tags": ["ThingApi"],
                    "parameters": [
                        {"name": "webshopUuid", "in": "path", "required": True, "type": "string"},
                        {"name": "colourFilter", "in": "query", "type": "string"},
                    ],
                    "responses": {"200": {}},
                }
            },
        },
        "definitions": {"ThingBody": {"type": "object", "properties": body_props}, **(extra_defs or {})},
    }


class SyntheticSpecSearchTests(unittest.TestCase):
    def test_nested_fields_are_dotted_and_nullable_wrappers_are_leaves(self):
        spec = Spec(_document(
            {
                "label": {"$ref": "#/definitions/v1NullableStringValue"},
                "parts": {"type": "array", "items": {"$ref": "#/definitions/Part"}},
            },
            {
                "v1NullableStringValue": {"type": "object", "properties": {"value": {"type": "string"}}},
                "Part": {"type": "object", "properties": {"widgetCount": {"type": "integer"}}},
            },
        ))
        op = spec.get("ThingApi_update")
        self.assertEqual(spec._field_names(op), ("label", "parts", "parts.widgetCount"))
        hit = spec.search("widget")
        self.assertEqual(_ids(hit), ["ThingApi_update"])
        self.assertEqual(hit[0].matched_fields, ("parts.widgetCount",))
        # The wrapper's inner "value" is not a field of the operation.
        self.assertEqual(spec.search("value"), [])

    def test_query_parameter_names_are_searched(self):
        spec = Spec(_document({}))
        self.assertEqual(_ids(spec.search("colour")), ["ThingApi_findAll"])

    def test_field_must_contain_every_word_of_a_token(self):
        spec = Spec(_document({"ownerUuid": {"type": "string"}}))
        # "predecessorUuid" must not match ownerUuid just because both say uuid
        # (the paths' {webshopUuid} still match "uuid", as before).
        for op in spec.search("predecessorUuid"):
            self.assertEqual(op.matched_fields, ())

    def test_recursive_definitions_terminate(self):
        spec = Spec(_document(
            {"child": {"$ref": "#/definitions/ThingBody"}, "nodeName": {"type": "string"}}
        ))
        self.assertEqual(spec._field_names(spec.get("ThingApi_update")), ("child", "nodeName"))


if __name__ == "__main__":
    unittest.main()
