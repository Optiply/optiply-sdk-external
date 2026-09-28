"""Synthetic, offline regressions for the 2026-09-17 acceptance report."""
import json
import os
import unittest
from unittest.mock import patch
import httpx
from mcp.server.fastmcp.exceptions import ToolError
from optiply import OptiplyClient
from optiply.client import OptiplyError
from optiply import params, mcp_server

UUID = "00000000-0000-0000-0000-000000000001"


class AcceptanceContractTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                     if not k.startswith("OPTIPLY_")}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.client = OptiplyClient(bearer_token="offline-fixture-not-a-token",
                                   default_webshop_uuid=UUID, strict_tenant=True)
        self.addCleanup(self.client.close)
        self.send = patch.object(httpx.Client, "request",
                                 side_effect=AssertionError("Network prohibited")).start()
        self.addCleanup(patch.stopall)
        mcp_server._client = self.client
        self.addCleanup(setattr, mcp_server, "_client", None)

    def test_report_scope_and_all_operation_descriptions(self):
        matrix = params.ACCEPTANCE_WRITE_REPORT
        self.assertEqual(len(matrix), 18)
        self.assertEqual(sum(x["result"] == "reported-pass" for x in matrix.values()), 14)
        for operation, observation in matrix.items():
            self.assertIsNotNone(self.client.spec.get(operation))
            info = mcp_server.optiply_describe_operation(operation)
            report = info["wire_semantics"]["acceptance_report"]
            self.assertEqual(report["environment"], "acceptance")
            self.assertEqual(report["received_at"], "2026-09-17")
            self.assertIn("inconclusive", report["limitation"])
            self.assertEqual(report["result"], observation["result"])
            self.assertNotEqual(params.verification(operation), "live-broken")
            self.assertEqual(self.client.effect(operation)["wire_semantics"], info["wire_semantics"])
        for operation in ("BuyOrderService_update", "BuyOrderService_createBuyOrderLine",
                          "BuyOrderService_multipleBuyOrderLinesUpdate", "BuyOrderService_deleteBuyOrderLines"):
            self.assertEqual(matrix[operation]["result"], "blocked-not-tested")

    def test_operation_specific_notes_schema_and_dry_run(self):
        definitions = self.client.spec.document["definitions"]
        self.assertEqual(definitions["apiv2CreateRequest"]["properties"]["notes"]["type"], "string")
        for definition in ("v2PromotionServiceV2updateBody", "v2BuyOrderServiceupdateBody"):
            self.assertEqual(definitions[definition]["properties"]["notes"]["$ref"],
                             "#/definitions/v1NullableStringValue")
        cases = [("PromotionServiceV2_create", {}, {"webshopUUID": UUID, "notes": "synthetic"}),
                 ("PromotionServiceV2_update", {"uuid": UUID},
                  {"webshopUUID": UUID, "notes": {"value": "synthetic"}}),
                 ("BuyOrderService_update", {"buyOrderUuid": UUID},
                  {"notes": {"value": "synthetic"}})]
        for operation, path, body in cases:
            self.assertEqual(self.client.call(operation, path_params=path, body=body,
                                              dry_run=True).data["body"], body)
        self.send.assert_not_called()

    def test_supplier_product_request_and_response_contract(self):
        definitions = self.client.spec.document["definitions"]
        self.assertEqual(set(definitions["v1CreateSupplierProductResponse"]["properties"]), {"result"})
        products = definitions["v1MultipleSupplierProductUpdateRequest"]["properties"]["products"]
        self.assertEqual(products["items"]["$ref"], "#/definitions/apiv1SupplierProduct")
        body = {"webshopId": "1", "products": [{"id": "2", "name": "synthetic-preserved-field"}]}
        self.assertEqual(self.client.call("SupplierProductService_multipleUpdate", body=body,
                                         dry_run=True).data["body"], body)
        # Synthetic transport response: no fabricated identifier added by the SDK.
        response = httpx.Response(200, json={"result": True})
        result = self.client._shape(self.client.spec.get("SupplierProductService_create"), response)
        self.assertEqual(result.data, {"result": True})
        contract = self.client.effect("SupplierProductService_updateUsingUUID")["wire_semantics"]
        self.assertIn("webshopId", json.dumps(contract))
        self.assertIn("tenant_safety_gap", contract)
        self.send.assert_not_called()

    def test_page_from_not_number_and_no_invented_cap(self):
        page = self.client.spec.document["definitions"]["searchv1Page"]["properties"]
        self.assertIn("from", page)
        self.assertNotIn("number", page)
        seen = []
        def respond(method, url, **kwargs):
            seen.append(kwargs["json"]["queryData"]["page"])
            return httpx.Response(200, json={"products": [], "meta": {"page": {"current": "1"}}})
        self.send.side_effect = respond
        mcp_server.optiply_list_supplier_products(page=1, size=100)
        self.assertEqual(seen, [{"size": 100, "from": "1"}])
        self.assertNotIn("SupplierProductService_findAllSupplierProducts", params.QUERY_DATA_CONTRACT["max_page_size"])

    def test_mutation_transport_failures_are_unknown_and_never_retried(self):
        for failure in (httpx.ReadTimeout("synthetic timeout"), httpx.ConnectError("synthetic disconnect")):
            self.send.reset_mock()
            self.send.side_effect = failure
            with self.assertRaises(OptiplyError) as caught:
                self.client.call("PromotionServiceV2_create", body={"webshopUUID": UUID,
                                 "name": "synthetic", "startDate": "2099-01-01", "endDate": "2099-01-02"})
            self.assertEqual(self.send.call_count, 1)
            self.assertEqual(caught.exception.body["outcome"], "unknown")
            self.assertIs(caught.exception.body["retry_safe"], False)
            self.assertIn("Do not blindly retry", str(caught.exception))
            self.assertIsNone(caught.exception.status)

    def test_mcp_preserves_unknown_write_disclosure(self):
        self.send.side_effect = httpx.ReadTimeout("synthetic timeout")
        # Failures are raised as ToolError so MCP reports isError=true; the
        # disclosure travels in the error's JSON text.
        with self.assertRaises(ToolError) as caught:
            mcp_server.optiply_call("PromotionServiceV2_create", body={"webshopUUID": UUID,
                                    "name": "synthetic", "startDate": "2099-01-01", "endDate": "2099-01-02"})
        self.assertEqual(self.send.call_count, 1)
        self.assertIn('"outcome": "unknown"', str(caught.exception))
        self.assertIn('"retry_safe": false', str(caught.exception))

    def test_read_timeout_does_not_claim_unknown_write(self):
        self.send.side_effect = httpx.ReadTimeout("synthetic timeout")
        with self.assertRaises(OptiplyError) as caught:
            self.client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 1}}})
        self.assertEqual(self.send.call_count, 1)
        self.assertIsNone(caught.exception.body)

    def test_no_blind_retry_for_429_or_500(self):
        for status in (429, 500):
            self.send.reset_mock()
            self.send.side_effect = None
            self.send.return_value = httpx.Response(status, json={"message": "synthetic"})
            with self.assertRaises(OptiplyError) as caught:
                self.client.call("PromotionServiceV2_create", body={"webshopUUID": UUID,
                                 "name": "synthetic", "startDate": "2099-01-01", "endDate": "2099-01-02"})
            self.assertEqual(self.send.call_count, 1)
            self.assertEqual(caught.exception.status, status)


if __name__ == "__main__":
    unittest.main()
