"""Offline disclosure/request regressions; no backend switch is simulated or certified."""
import os
import unittest
from unittest.mock import patch

import httpx
from optiply import OptiplyClient, mcp_server

UUID = "00000000-0000-0000-0000-000000000001"
SINGLE = "SupplierProductService_updateUsingUUID"
BATCH = "SupplierProductService_batchUpdateSupplierProducts"


class PreferredSupplierSwitchTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                     if not k.startswith("OPTIPLY_")}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.client = OptiplyClient(bearer_token="offline-fixture-not-a-token",
                                   default_webshop_uuid=UUID)
        self.addCleanup(self.client.close)
        self.network = patch.object(httpx.Client, "request",
                                    side_effect=AssertionError("Network prohibited"))
        self.send = self.network.start()
        self.addCleanup(self.network.stop)
        old = mcp_server._client
        mcp_server._client = self.client
        self.addCleanup(setattr, mcp_server, "_client", old)

    def test_both_write_packets_disclose_temporary_routing_and_scope(self):
        rules = []
        for operation in (SINGLE, BATCH):
            info = mcp_server.optiply_describe_operation(operation)
            effect = mcp_server.optiply_describe_effect(operation)
            self.assertEqual(info["wire_semantics"], effect["wire_semantics"])
            rule = info["wire_semantics"]["preferred_supplier_switch"]
            rules.append(rule)
            self.assertEqual(rule["status"], "temporary-workaround")
            self.assertEqual(rule["observed_at"], "2026-12-07")
            self.assertIn(SINGLE, rule["write_rule"])
            self.assertIn(BATCH, rule["write_rule"])
            self.assertIn("different preferred", rule["condition"])
            self.assertIn("500 INTERNAL_ERROR", rule["batch_failure"])
            self.assertIn("whole batch", rule["batch_failure"])
            self.assertIn("not a universal", rule["batch_failure"])
            self.assertIn("other fields", rule["batch_allowed"])
            self.assertIn("no preferred", rule["batch_allowed"])
            self.assertIn("webshopId", rule["body_rule"])
            self.assertIn("same tenant", rule["body_rule"])
            self.assertIn("no automatic", rule["verification"])
            self.assertIn("Ricardo", rule["lift_when"])
            self.assertIn("fix has shipped", rule["lift_when"])
            self.assertIn("no independent", rule["evidence_scope"])
            self.assertEqual(effect["risk"], "write")
        self.assertEqual(rules[0], rules[1])
        self.send.assert_not_called()

    def test_single_dry_run_uses_new_link_and_preserves_numeric_tenant(self):
        # Swagger encodes this numeric int64 identifier as a JSON string.
        body = {"webshopId": "1", "preferred": True}
        field = next(x for x in self.client.effect(SINGLE)["required_body_fields"]
                     if x["name"] == "webshopId")
        self.assertEqual(field["type"], "string")
        self.assertTrue(body["webshopId"].isdecimal())
        result = self.client.call(SINGLE, path_params={"supplier_product_uuid": UUID},
                                  body=body, dry_run=True).data
        self.assertEqual(result["body"], body)
        self.assertIn("/api/supply/v1/supplier/product/uuid/" + UUID, result["url"])
        self.send.assert_not_called()

    def test_other_field_batch_dry_run_is_not_rerouted(self):
        body = {"supplierProducts": [{"uuid": UUID, "price": 12.5}]}
        result = self.client.call(BATCH, body=body, dry_run=True).data
        self.assertEqual(result["body"], body)
        self.assertIn("/api/supply/v2/" + UUID + "/supplier-products/update", result["url"])
        self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
