"""MCP tool errors, list truncation and backend-detail redaction.

Runs the real FastMCP server over an in-memory MCP session against a mocked
HTTP transport, so `isError` is checked on the actual protocol result.
"""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import httpx
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from optiply import mcp_server
from optiply.client import OptiplyClient, OptiplyError, shows_internal_details

WEBSHOP = "00000000-0000-0000-0000-000000000001"

SQL_500 = {
    "code": 13,
    "message": (
        "org.springframework.jdbc.BadSqlGrammarException: PreparedStatementCallback; "
        "bad SQL grammar [select sp.id from supplier_products sp where sp.webshop_id = ?]"
    ),
    "details": [{"reason": "INTERNAL_ERROR", "metadata": {"error_code": "1000", "service": "optiply-ms-supply"}}],
}


@pytest.fixture(autouse=True)
def _no_optiply_env():
    with patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("OPTIPLY_")}, clear=True):
        yield


def _client(handler, **kwargs) -> OptiplyClient:
    c = OptiplyClient(bearer_token="offline-fixture-not-a-token", default_webshop_uuid=WEBSHOP, **kwargs)
    c._http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return c


def _items(n: int) -> list[dict]:
    return [{"uuid": f"{i:08d}", "name": f"Supplier product {i}", "notes": "x" * 400} for i in range(n)]


async def _call_tool(client: OptiplyClient, name: str, arguments: dict):
    mcp_server._client = client
    try:
        async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
            return await session.call_tool(name, arguments)
    finally:
        mcp_server._client = None


def _payload(result) -> dict:
    text = result.content[0].text
    return json.loads(text[text.index("{"):])


# ---------- isError ----------

@pytest.mark.anyio
async def test_api_error_is_reported_as_tool_error():
    client = _client(lambda req: httpx.Response(400, json={"code": 3, "message": "Page size must be greater than 0"}))
    result = await _call_tool(client, "optiply_list_suppliers", {"size": 0})
    assert result.isError is True
    payload = _payload(result)
    assert payload["error"] == "api_error"
    assert payload["status"] == 400
    assert "Page size must be greater than 0" in payload["message"]


@pytest.mark.anyio
async def test_sdk_refusal_is_reported_as_tool_error():
    client = _client(lambda req: httpx.Response(200, json={}), allow_writes=False)
    result = await _call_tool(client, "optiply_call", {"operation_id": "SupplierService_update",
                                                       "path_params": {"uuid": "abc"}, "body": {"name": "x"}})
    assert result.isError is True
    assert _payload(result)["error"] == "confirmation_required"


@pytest.mark.anyio
async def test_unknown_operation_is_reported_as_tool_error():
    client = _client(lambda req: httpx.Response(200, json={}))
    result = await _call_tool(client, "optiply_describe_operation", {"operation_id": "no_such_operation"})
    assert result.isError is True
    assert _payload(result)["error"] == "unknown_operation"


@pytest.mark.anyio
async def test_success_is_not_an_error():
    client = _client(lambda req: httpx.Response(200, json={"suppliers": _items(3)}))
    result = await _call_tool(client, "optiply_list_suppliers", {})
    assert result.isError is False


# ---------- backend-detail redaction ----------

@pytest.mark.anyio
async def test_server_error_does_not_leak_sql_or_class_names():
    client = _client(lambda req: httpx.Response(500, json=SQL_500))
    result = await _call_tool(client, "optiply_list_supplier_products", {})
    assert result.isError is True
    text = result.content[0].text
    for leaked in ("jdbc", "BadSqlGrammarException", "select sp.id", "from supplier_products", "optiply-ms-supply"):
        assert leaked not in text
    payload = _payload(result)
    assert payload["status"] == 500
    assert "body" not in payload
    assert "INTERNAL_ERROR [1000]" in payload["message"]


def test_raw_detail_stays_on_the_exception_for_callers():
    # optiply-agent's gap classifier reads the raw 500 message; it must survive.
    client = _client(lambda req: httpx.Response(500, json=SQL_500))
    with pytest.raises(OptiplyError) as info:
        client.call("SupplierProductService_findAllSupplierProducts",
                    body={"queryData": {"page": {"size": 25, "from": "0"}}})
    exc = info.value
    assert "BadSqlGrammarException" in str(exc)
    assert exc.body == SQL_500
    assert "BadSqlGrammarException" not in exc.public_message
    assert exc.public_body is None


def test_validation_style_server_error_keeps_its_message():
    body = {"code": 13, "message": "The search query must contain a date filter on the PLANNED_DATE field"}
    client = _client(lambda req: httpx.Response(500, json=body))
    with pytest.raises(OptiplyError) as info:
        client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 25}}})
    assert "must contain a date filter on the PLANNED_DATE field" in info.value.public_message


@pytest.mark.parametrize("text", [
    "Can't convert key of class java.util.UUID to class io.confluent.kafka.serializers.protobuf.KafkaProtobufSerializer",
    "IllegalArgumentException: Invalid UUID string: ",
    "ERROR: duplicate key value violates unique constraint \"uq_supplier\"",
    "at com.optiply.supply.SupplierController.find(SupplierController.java:88)",
    "ERROR: relation \"supplier_products\" does not exist",
])
def test_internal_details_are_detected(text):
    assert shows_internal_details(text)


@pytest.mark.parametrize("text", [
    "Page size must be greater than 0",
    "proto: syntax error (line 1:10): unexpected token \"x\"",
    "CONSTRAINT_ERROR",
    "Request to https://api.optiply.com/api/supply/v1 failed",
    "The search query must contain a date filter on the PLANNED_DATE field",
])
def test_ordinary_messages_are_not_flagged(text):
    assert not shows_internal_details(text)


# ---------- truncation ----------

def test_truncation_keeps_what_fits_not_a_fixed_25():
    client = _client(lambda req: httpx.Response(200, json={"supplierProducts": _items(200), "meta": {"total": 200}}))
    result = client.call("SupplierProductService_findAllSupplierProducts",
                         body={"queryData": {"page": {"size": 200, "from": "0"}}})
    data = result.data
    kept = len(data["supplierProducts"])
    assert result.truncated
    assert 25 < kept < 200
    assert data["_truncated"]["total_items"] == 200
    assert data["_truncated"]["items_returned"] == kept
    assert data["meta"] == {"total": 200}
    assert len(json.dumps(data)) <= client.max_response_chars


def test_response_within_budget_is_not_truncated():
    client = _client(lambda req: httpx.Response(200, json={"suppliers": _items(100)}))
    result = client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 100}}})
    assert not result.truncated
    assert len(result.data["suppliers"]) == 100


def test_truncate_list_to_still_caps_the_count():
    client = _client(lambda req: httpx.Response(200, json={"suppliers": _items(200)}), truncate_list_to=10)
    result = client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 200}}})
    assert len(result.data["suppliers"]) == 10


def test_bare_list_response_is_trimmed_to_budget():
    client = _client(lambda req: httpx.Response(200, json=_items(500)), max_response_chars=20_000)
    result = client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 500}}})
    assert result.truncated
    assert 0 < len(result.data["items"]) < 500
    assert len(json.dumps(result.data)) <= 20_000


@pytest.fixture
def anyio_backend():
    return "asyncio"
