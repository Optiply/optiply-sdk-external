"""Offline contract and synthetic pagination regressions; no live API claims."""
import json
import unittest
from unittest.mock import patch
from typing import Any, cast

import httpx

from optiply import params, mcp_server
from optiply.client import OptiplyClient

READS = (
    "BuyOrderConceptServiceV2_findConceptOrderLines",
    "BuyOrderConceptServiceV2_findConceptOrderAvailableProducts",
    "ProposedBuyOrderServiceV2_findProposedBuyOrderLines",
    "ProposedBuyOrderServiceV2_findProposedBuyOrderAvailableProducts",
    "ManualOrderServiceV2_findManualOrderSessionProducts",
    "ManualOrderServiceV2_findAvailableProducts",
)
FIXTURE_UUID = "00000000-0000-0000-0000-000000000001"


def _body(op: str) -> dict[str, Any]:
    return cast(dict[str, Any], params.body_contract(op))


class OrderLinePagingTests(unittest.TestCase):
    def test_describe_and_effect_expose_all_six_conservative_recipes(self):
        client = OptiplyClient(bearer_token="synthetic-offline-token")
        self.addCleanup(client.close)
        with patch.object(mcp_server, "client", return_value=client), patch.object(client, "_send", side_effect=AssertionError("network forbidden")):
            for op in READS:
                with self.subTest(op=op):
                    desc = mcp_server.optiply_describe_operation(op)["wire_semantics"]
                    paging = desc["line_read_paging"]
                    self.assertEqual(paging["recommended_max_page_size"], 25)
                    self.assertEqual(paging["first_page"], {"size": 25, "from": "0"})
                    self.assertIn("page index", paging["next_page"])
                    self.assertIn("totalElements", paging["stop"])
                    self.assertIn("short nonempty", paging["stop"])
                    self.assertIn("incomplete read", paging["completeness"])
                    self.assertIn("next_page", paging["sdk_truncation"])
                    self.assertIn("only to concept lines", paging["evidence"])
                    self.assertEqual(client.effect(op)["wire_semantics"]["line_read_paging"], paging)
                    json.dumps(desc)
            note = _body(READS[0])["paging_note"]
            self.assertIn("2026-11-13", note)
            self.assertIn("25+25+16", note)
            self.assertIn("at most 25", note)
            self.assertIn("session_recipe", _body(READS[0]))
            for op in params.SESSION_BOUND_OPERATIONS:
                if op.startswith("ComposedAssemblyOrderService_"):
                    self.assertNotIn("line_read_paging", _body(op))

    def _client(self):
        client = OptiplyClient(bearer_token="synthetic-offline-token", default_webshop_uuid=FIXTURE_UUID)
        self.addCleanup(client.close)
        calls = []
        rows = [{"uuid": str(i), "quantity": "5"} for i in range(66)]

        def handler(request):
            page = json.loads(request.content)["queryData"]["page"]
            size, index = int(page["size"]), int(page["from"])
            calls.append((size, index))
            # Synthetic model of the report, not a server implementation assertion.
            start = size * index
            return httpx.Response(200, json={
                "orderLines": rows[start:start + min(size, 28)],
                "meta": {"page": {"current": str(index), "size": size, "totalElements": 66}},
            })

        client._http = httpx.Client(transport=httpx.MockTransport(handler))
        return client, calls

    def _page(self, client, size, index):
        return client.call(READS[0], path_params={"uuid": FIXTURE_UUID}, body={
            "sessionUuid": FIXTURE_UUID,
            "queryData": {"page": {"size": size, "from": str(index)}},
        }).data

    def test_size_25_collects_66_then_stops_at_total_or_empty(self):
        client, calls = self._client()
        size = _body(READS[0])["line_read_paging"]["first_page"]["size"]
        seen, lengths = set(), []
        for index in range(4):
            data = self._page(client, size, index)
            lengths.append(len(data["orderLines"]))
            seen.update(row["uuid"] for row in data["orderLines"])
            if not data["orderLines"] or len(seen) >= data["meta"]["page"]["totalElements"]:
                break
        self.assertEqual(lengths, [25, 25, 16])
        self.assertEqual(len(seen), 66)
        self.assertEqual(calls, [(25, 0), (25, 1), (25, 2)])
        self.assertEqual(self._page(client, size, 3)["orderLines"], [])

    def test_blind_size_50_advance_can_skip_reported_rows(self):
        client, _ = self._client()
        first = self._page(client, 50, 0)["orderLines"]
        second = self._page(client, 50, 1)["orderLines"]
        self.assertEqual((len(first), len(second)), (28, 16))
        self.assertEqual(second[0]["uuid"], "50")
        self.assertNotIn("28", {row["uuid"] for row in first + second})
        self.assertLess(len(first + second), 66)


if __name__ == "__main__":
    unittest.main()
