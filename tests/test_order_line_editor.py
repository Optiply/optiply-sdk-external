"""Offline regressions for all three order-editor channels and save boundaries."""
import json
from pathlib import Path
import unittest
from typing import Any, cast
from unittest.mock import patch

from optiply import params, mcp_server
from optiply.client import OptiplyClient
from optiply.spec import default_spec_path, load_spec


class OrderLineEditorTests(unittest.TestCase):
    def test_channels_auth_status_and_bulk(self):
        c = cast(dict[str, Any], params.ORDER_LINE_EDITOR_CONTRACT)
        self.assertEqual(set(c["channels"]), {"MANUAL", "CONCEPT", "PROPOSED"})
        self.assertIn("/concept/{draftUuid}", c["channels"]["CONCEPT"])
        self.assertIn("/proposed", c["channels"]["PROPOSED"])
        for name in ("CONCEPT", "PROPOSED"):
            self.assertIn("orderMomentType", c["channels"][name])
        self.assertEqual(c["production_ws_base"], "wss://app.optiply.com/api/buy-order/v1")
        self.assertEqual(c["acceptance_ws_base"], "wss://dashboard.acceptance.optiply.com/api/buy-order/edge")
        self.assertEqual(set(c["status"]), {"ADDED", "EXISTING", "REMOVED"})
        self.assertIn("omit quantity", c["status"]["REMOVED"])
        self.assertEqual(c["edit"]["type"], "edit")
        self.assertIn("token", c["edit"])
        self.assertEqual(c["edit"]["data"]["quantity"], 5)
        self.assertEqual(set(c["optional_single_fields"]), {"quantity", "price", "weight", "volume", "factor", "notBeingBought"})
        bulk = c["bulk_edit"]
        self.assertEqual((bulk["min_lines"], bulk["max_lines"]), (1, 200))
        self.assertEqual(set(bulk["data"]), {"status", "orderLines"})
        self.assertIn("token", bulk)
        self.assertIn("OK/FAILED", bulk["reply"])
        self.assertIn("no per-line", bulk["reply"])
        self.assertIn("no reply", c["replies"]["filtered"])
        self.assertIn("never blindly retry", c["replies"]["filtered"])
        self.assertIn("never the read session", c["session_isolation"])
        self.assertIn("manual single edits reject", c["channel_differences"])
        schema = load_spec(default_spec_path()).document["definitions"]["v2OrderLine"]
        self.assertEqual(schema["properties"]["quantity"], {"type": "string", "format": "int64", "title": schema["properties"]["quantity"]["title"]})
        self.assertIn('"5"', c["replies"]["quantity"])

    def test_draft_and_proposed_saves_are_not_interchangeable(self):
        update = cast(dict[str, Any], params.body_contract("BuyOrderConceptServiceV2_update"))
        draft = update["draft_line_workflow"]
        self.assertEqual(draft["save_body"]["orderType"], "CONCEPT")
        self.assertEqual(draft["save_body"]["sessionUuid"], "<editing session>")
        self.assertIn("<current boolean>", draft["save_body"]["planningTrigger"])
        create = cast(dict[str, Any], params.body_contract("BuyOrderConceptServiceV2_create"))
        proposed = create["proposed_line_workflow"]
        self.assertEqual(proposed["save_body"], {
            "orderType": "PROPOSED", "sessionUuid": "<editing session>",
            "supplierUuid": "<supplier>", "orderMomentUuid": "<selected order moment>",
            "factor": 1, "planningTrigger": "<current boolean>", "assembly": False,
        })
        self.assertIn("unedited", proposed["unedited_copy"])
        self.assertIn("purchaseSettings.sessionUuid", proposed["placement"])
        self.assertIn("only when unedited", create["order_editor_session"]["note"])
        self.assertIn("PROPOSED", create["order_editor_session"]["generate_with"])
        self.assertIn("PROPOSED", create["order_editor_session"]["context_fields"])
        self.assertIn("token", create["manual_line_workflow"]["edit"])
        self.assertIn("fresh CONCEPT", str(proposed["steps"]))

    def test_describe_and_effect_surface_contracts_without_transport(self):
        client = OptiplyClient(bearer_token="synthetic-offline-token")
        try:
            with patch.object(mcp_server, "client", return_value=client), patch.object(client, "_send", side_effect=AssertionError("network forbidden")):
                for op, key in (
                    ("BuyOrderConceptServiceV2_update", "draft_line_workflow"),
                    ("BuyOrderConceptServiceV2_create", "proposed_line_workflow"),
                    ("ProposedBuyOrderServiceV2_findProposedBuyOrderOverview", "order_moment_lookup"),
                ):
                    with self.subTest(op=op):
                        desc = mcp_server.optiply_describe_operation(op)
                        self.assertIn(key, desc["wire_semantics"])
                        effect = client.effect(op)
                        self.assertIn(key, effect["wire_semantics"])
                        json.dumps(desc)  # MCP payload is serializable, no transport needed.
                for op in ("BuyOrderConceptServiceV2_findConceptOrderLines", "ProposedBuyOrderServiceV2_findProposedBuyOrderLines"):
                    desc = mcp_server.optiply_describe_operation(op)
                    self.assertEqual(desc["wire_semantics"]["order_line_editor"]["channels"], params.ORDER_LINE_EDITOR_CONTRACT["channels"])
        finally:
            client.close()

    def test_overview_lookup_and_documented_examples(self):
        lookup = cast(dict[str, Any], params.body_contract("ProposedBuyOrderServiceV2_findProposedBuyOrderOverview"))["order_moment_lookup"]
        self.assertEqual(lookup["source_operation"], "ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews")
        self.assertIn("orderMoment: null", lookup["query"])
        doc = (Path(__file__).resolve().parents[1] / "ORDER_LINE_EDITING.md").read_text()
        import re
        examples = [json.loads(body) for body in re.findall(r"```json\n(.*?)\n```", doc, re.S)]
        self.assertEqual(len(examples), 4)
        for edit in examples[:2]:
            self.assertIn("token", edit)
        self.assertEqual(examples[2]["orderType"], "CONCEPT")
        self.assertEqual(examples[3]["orderType"], "PROPOSED")
        self.assertEqual(examples[2]["sessionUuid"], examples[3]["sessionUuid"])
        self.assertIn("not WebSocket clients", doc)


if __name__ == "__main__":
    unittest.main()
