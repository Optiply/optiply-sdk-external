"""Offline regression for saving a proposed order as a draft."""
import os
import unittest
from unittest.mock import patch

import httpx

from optiply import OptiplyClient, mcp_server, params


UUID = "00000000-0000-0000-0000-000000000001"
ORDER_MOMENT_UUID = "00000000-0000-0000-0000-000000000002"


class ProposedOrderDraftContractTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            {key: value for key, value in os.environ.items() if not key.startswith("OPTIPLY_")},
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = OptiplyClient(
            bearer_token="offline-fixture-not-a-token",
            default_webshop_uuid=UUID,
            strict_tenant=True,
        )
        self.addCleanup(self.client.close)
        self.send = patch.object(
            httpx.Client,
            "request",
            side_effect=AssertionError("Network prohibited"),
        ).start()
        self.addCleanup(patch.stopall)
        mcp_server._client = self.client
        self.addCleanup(setattr, mcp_server, "_client", None)

    def test_task_payload_uses_only_body_schema_fields(self):
        contract = params.body_contract("BuyOrderConceptServiceV2_create")
        assert contract is not None
        task = contract["task"]
        assert isinstance(task, dict)
        self.assertEqual(task["name"], "Save a proposed order as a draft")
        payload = {
            "supplierUuid": UUID,
            "orderType": "PROPOSED",
            "planningTrigger": False,
            "assembly": False,
            "orderMomentUuid": ORDER_MOMENT_UUID,
        }
        body_schema = self.client.spec.document["definitions"][
            "v2BuyOrderConceptServiceV2createBody"
        ]["properties"]
        self.assertLessEqual(set(payload), set(body_schema))
        self.assertNotIn("supplierName", payload)
        dry_run = self.client.call(
            "BuyOrderConceptServiceV2_create", body=payload, dry_run=True
        ).data
        self.assertEqual(dry_run["body"], payload)
        self.send.assert_not_called()

    def test_order_type_enum_default_and_warning_are_explicit(self):
        schema = self.client.spec.document["definitions"]["v2OrderType"]
        self.assertEqual(schema["enum"], ["CONCEPT", "PROPOSED", "MANUAL"])
        self.assertEqual(schema["default"], "CONCEPT")
        contract = params.body_contract("BuyOrderConceptServiceV2_create")
        assert contract is not None
        order_type = contract["order_type"]
        assert isinstance(order_type, dict)
        self.assertEqual(order_type["allowed"], schema["enum"])
        self.assertEqual(order_type["default"], schema["default"])
        warning = order_type["warning"]
        assert isinstance(warning, str)
        for invalid in ("REGULAR", "REGULAR_PREPONED", "LOST_SALES", "BACKORDER"):
            self.assertIn(invalid, warning)

    def test_result_check_preserves_empty_draft_boundary(self):
        wire_semantics = mcp_server.optiply_describe_operation(
            "BuyOrderConceptServiceV2_create"
        )["wire_semantics"]
        result_check = wire_semantics["result_check"]
        self.assertIn("numberOfProducts", result_check)
        self.assertIn("source proposed order had products", result_check)
        self.assertIn("Empty manual drafts", result_check)
        self.assertIn("findConceptOrderLines", result_check)
        self.assertIn("sessionUuid", result_check)
        self.assertIn("27 of 27", wire_semantics["confirmed"])
        self.assertIn("supplierName", wire_semantics["confirmed"])


if __name__ == "__main__":
    unittest.main()
