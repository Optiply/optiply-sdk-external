"""MCP tool errors, list truncation and backend-detail redaction.

Runs the real FastMCP server over an in-memory MCP session against a mocked
HTTP transport, so `isError` is checked on the actual protocol result. Uses
stdlib unittest because that is the repository's documented maintainer gate.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import httpx
from mcp.shared.memory import create_connected_server_and_client_session

from optiply import mcp_server
from optiply.client import OptiplyClient, OptiplyError, shows_internal_details

SPEC = Path(__file__).resolve().parent.parent / "api_swagger.json"
WEBSHOP = "00000000-0000-0000-0000-000000000001"

SQL_500 = {
    "code": 13,
    "message": (
        "org.springframework.jdbc.BadSqlGrammarException: PreparedStatementCallback; "
        "bad SQL grammar [select sp.id from supplier_products sp where sp.webshop_id = ?]"
    ),
    "details": [{"reason": "INTERNAL_ERROR", "metadata": {"error_code": "1000", "service": "optiply-ms-supply"}}],
}


def _client(handler, **kwargs) -> OptiplyClient:
    client = OptiplyClient(
        spec_path=SPEC,
        bearer_token="offline-fixture-not-a-token",
        default_webshop_uuid=WEBSHOP,
        **kwargs,
    )
    client._http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return client


def _items(n: int) -> list[dict]:
    return [{"uuid": f"{i:08d}", "name": f"Supplier product {i}", "notes": "x" * 400} for i in range(n)]


async def _call_tool(client: OptiplyClient, name: str, arguments: dict):
    mcp_server._client = client
    try:
        async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
            return await session.call_tool(name, arguments)
    finally:
        mcp_server._client = None
        client.close()


def _payload(result) -> dict:
    text = result.content[0].text
    return json.loads(text[text.index("{"):])


class McpProtocolErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_api_error_is_reported_as_tool_error(self):
        client = _client(lambda req: httpx.Response(400, json={"code": 3, "message": "Invalid filter field"}))
        # size=0 is refused before sending since 2026-09-29 (spec minimum 1),
        # so this uses a valid size and lets the API answer 400.
        result = await _call_tool(client, "optiply_list_suppliers", {"size": 25})
        self.assertIs(result.isError, True)
        payload = _payload(result)
        self.assertEqual(payload["error"], "api_error")
        self.assertEqual(payload["status"], 400)
        self.assertIn("Invalid filter field", payload["message"])

    async def test_sdk_refusal_is_reported_as_tool_error(self):
        client = _client(lambda req: httpx.Response(200, json={}), allow_writes=False)
        result = await _call_tool(
            client,
            "optiply_call",
            {"operation_id": "SupplierService_update", "path_params": {"uuid": "abc"}, "body": {"name": "x"}},
        )
        self.assertIs(result.isError, True)
        self.assertEqual(_payload(result)["error"], "confirmation_required")

    async def test_unknown_operation_is_reported_as_tool_error(self):
        client = _client(lambda req: httpx.Response(200, json={}))
        result = await _call_tool(client, "optiply_describe_operation", {"operation_id": "no_such_operation"})
        self.assertIs(result.isError, True)
        self.assertEqual(_payload(result)["error"], "unknown_operation")

    async def test_success_is_not_an_error(self):
        client = _client(lambda req: httpx.Response(200, json={"suppliers": _items(3)}))
        result = await _call_tool(client, "optiply_list_suppliers", {})
        self.assertIs(result.isError, False)

    async def test_server_error_does_not_leak_sql_or_class_names(self):
        client = _client(lambda req: httpx.Response(500, json=SQL_500))
        result = await _call_tool(client, "optiply_list_supplier_products", {})
        self.assertIs(result.isError, True)
        text = result.content[0].text
        for leaked in ("jdbc", "BadSqlGrammarException", "select sp.id", "from supplier_products", "optiply-ms-supply"):
            with self.subTest(leaked=leaked):
                self.assertNotIn(leaked, text)
        payload = _payload(result)
        self.assertEqual(payload["status"], 500)
        self.assertNotIn("body", payload)
        self.assertIn("INTERNAL_ERROR [1000]", payload["message"])


class ErrorRedactionAndTruncationTests(unittest.TestCase):
    def test_raw_detail_stays_on_the_exception_for_callers(self):
        client = _client(lambda req: httpx.Response(500, json=SQL_500))
        self.addCleanup(client.close)
        with self.assertRaises(OptiplyError) as caught:
            client.call(
                "SupplierProductService_findAllSupplierProducts",
                body={"queryData": {"page": {"size": 25, "from": "0"}}},
            )
        exc = caught.exception
        self.assertIn("BadSqlGrammarException", str(exc))
        self.assertEqual(exc.body, SQL_500)
        self.assertNotIn("BadSqlGrammarException", exc.public_message)
        self.assertIsNone(exc.public_body)

    def test_validation_style_server_error_keeps_its_message(self):
        body = {"code": 13, "message": "The search query must contain a date filter on the PLANNED_DATE field"}
        client = _client(lambda req: httpx.Response(500, json=body))
        self.addCleanup(client.close)
        with self.assertRaises(OptiplyError) as caught:
            client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 25}}})
        self.assertIn("must contain a date filter on the PLANNED_DATE field", caught.exception.public_message)

    def test_internal_details_are_detected(self):
        samples = (
            "Can't convert key of class java.util.UUID to class io.confluent.kafka.serializers.protobuf.KafkaProtobufSerializer",
            "IllegalArgumentException: Invalid UUID string: ",
            "ERROR: duplicate key value violates unique constraint \"uq_supplier\"",
            "at com.optiply.supply.SupplierController.find(SupplierController.java:88)",
            "ERROR: relation \"supplier_products\" does not exist",
        )
        for text in samples:
            with self.subTest(text=text):
                self.assertTrue(shows_internal_details(text))

    def test_ordinary_messages_are_not_flagged(self):
        samples = (
            "Page size must be greater than 0",
            "proto: syntax error (line 1:10): unexpected token \"x\"",
            "CONSTRAINT_ERROR",
            "Request to https://api.optiply.com/api/supply/v1 failed",
            "The search query must contain a date filter on the PLANNED_DATE field",
        )
        for text in samples:
            with self.subTest(text=text):
                self.assertFalse(shows_internal_details(text))

    def test_truncation_keeps_what_fits_not_a_fixed_25(self):
        client = _client(lambda req: httpx.Response(200, json={"supplierProducts": _items(200), "meta": {"total": 200}}))
        self.addCleanup(client.close)
        result = client.call(
            "SupplierProductService_findAllSupplierProducts",
            body={"queryData": {"page": {"size": 200, "from": "0"}}},
        )
        data = result.data
        kept = len(data["supplierProducts"])
        self.assertTrue(result.truncated)
        self.assertGreater(kept, 25)
        self.assertLess(kept, 200)
        self.assertEqual(data["_truncated"]["total_items"], 200)
        self.assertEqual(data["_truncated"]["items_returned"], kept)
        self.assertEqual(data["meta"], {"total": 200})
        self.assertLessEqual(len(json.dumps(data)), client.max_response_chars)

    def test_response_within_budget_is_not_truncated(self):
        client = _client(lambda req: httpx.Response(200, json={"suppliers": _items(100)}))
        self.addCleanup(client.close)
        result = client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 100}}})
        self.assertFalse(result.truncated)
        self.assertEqual(len(result.data["suppliers"]), 100)

    def test_truncate_list_to_still_caps_the_count(self):
        client = _client(lambda req: httpx.Response(200, json={"suppliers": _items(200)}), truncate_list_to=10)
        self.addCleanup(client.close)
        result = client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 200}}})
        self.assertEqual(len(result.data["suppliers"]), 10)

    def test_bare_list_response_is_trimmed_to_budget(self):
        client = _client(lambda req: httpx.Response(200, json=_items(500)), max_response_chars=20_000)
        self.addCleanup(client.close)
        result = client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 500}}})
        self.assertTrue(result.truncated)
        self.assertGreater(len(result.data["items"]), 0)
        self.assertLess(len(result.data["items"]), 500)
        self.assertLessEqual(len(json.dumps(result.data)), 20_000)


if __name__ == "__main__":
    unittest.main()
