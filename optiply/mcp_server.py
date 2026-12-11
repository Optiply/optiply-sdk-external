"""Optiply MCP server — external/customer-agent-safe edition.

Exposes reviewed production-configured operations through a small discovery
and dispatch surface. The full configuration catalog includes unresolved
resources; catalog completeness is not callable-contract or release completeness.
Library stream() handles event streams. Credentials stay outside tool arguments.

Run:
    optiply login && optiply-mcp --read-only
    (or with service credentials: OPTIPLY_CLIENT_ID=... OPTIPLY_CLIENT_SECRET=... optiply-mcp)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import base64
from typing import Any, NoReturn

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from . import params as param_map
from .auth import AuthError
from .client import (
    DEFAULT_MAX_RESPONSE_CHARS,
    ConfirmationRequired,
    InvalidBody,
    KnownBroken,
    OptiplyClient,
    OptiplyError,
    TenantMismatch,
)

logger = logging.getLogger(__name__)

mcp = FastMCP("optiply")

_client: OptiplyClient | None = None


def client() -> OptiplyClient:
    if _client is None:
        raise RuntimeError("Server not initialised")
    return _client


def _error(exc: Exception) -> dict[str, Any]:
    """The structured error an MCP client sees. API errors carry the SDK's
    public message and body, which leave out backend internals (class names,
    SQL); the raw error is logged server-side instead."""
    if isinstance(exc, TenantMismatch):
        return {"error": "tenant_mismatch", "message": str(exc)}
    if isinstance(exc, ConfirmationRequired):
        return {"error": "confirmation_required", "message": str(exc)}
    if isinstance(exc, KnownBroken):
        return {"error": "known_broken", "message": str(exc)}
    if isinstance(exc, AuthError):
        return {"error": "auth_expired", "message": str(exc)}
    if isinstance(exc, InvalidBody):
        return {"error": "invalid_body", "message": str(exc)}
    if isinstance(exc, OptiplyError):
        if exc.public_message != str(exc) or exc.body != exc.public_body:
            logger.warning("Optiply API error (raw, not returned to the client): %s | body=%s",
                           exc, exc.body)
        out: dict[str, Any] = {"error": "api_error", "message": exc.public_message, "status": exc.status}
        if exc.public_body is not None:
            out["body"] = exc.public_body
        return out
    logger.exception("Unexpected error in an Optiply MCP tool")
    return {"error": "unexpected", "message": str(exc)}


def _fail(payload: dict[str, Any]) -> NoReturn:
    """Fail the tool call. Raising is what makes FastMCP set isError=true on
    the result; returning an error dict reported every failure as a success.
    The JSON payload is the tool result's text content."""
    raise ToolError(json.dumps(payload, default=str))


def _raise(exc: Exception) -> NoReturn:
    _fail(_error(exc))


# --------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------

@mcp.tool()
def optiply_list_services() -> dict[str, Any]:
    """List the API service groups (suppliers, buy orders, products, etc.).

    Start here when you don't know which part of the API you need. Returns each
    service with its operation counts.
    """
    services = client().spec.services()
    return {
        "services": services,
        "total_operations": sum(s["operations"] for s in services),
        "next": "Use optiply_search_operations or optiply_list_operations to drill in.",
    }


@mcp.tool()
def optiply_search_operations(query: str, limit: int = 15) -> dict[str, Any]:
    """Find operations by keyword across all services.

    Example queries: "list suppliers", "buy order lines", "stock forecast".
    This is usually the fastest way to locate the right operation.
    """
    results = client().spec.search(query, limit=limit)
    return {
        "query": query,
        "matches": [op.brief() for op in results],
        "next": "Call optiply_describe_operation before optiply_call.",
    }


@mcp.tool()
def optiply_list_operations(service: str, risk: str | None = None) -> dict[str, Any]:
    """List every operation in one service, optionally filtered by risk level.

    Args:
        service: Service name, e.g. "SupplierService" (partial matches work).
        risk: Optional filter — "read", "write", or "destructive".
    """
    ops = client().spec.by_service(service)
    if not ops:
        _fail({"error": "unknown_service", "message": f"No service matching '{service}'."})
    if risk:
        ops = [o for o in ops if o.risk == risk]
    return {"service": service, "operations": [op.brief() for op in ops]}


@mcp.tool()
def optiply_describe_operation(operation_id: str, schema_depth: int = 2) -> dict[str, Any]:
    """Show the full call signature for one operation.

    Returns path parameters, query parameters, the request body schema and the
    response schema. Call this before optiply_call so you send valid arguments.
    """
    spec = client().spec
    op = spec.get(operation_id)
    if op is None:
        _fail({
            "error": "unknown_operation",
            "suggestions": [o.operation_id for o in spec.search(operation_id, limit=5)],
        })
    result_note = param_map.NON_REST_NOTES.get("_concept_lines") if "concept" in op.path and "line" in op.path else None
    return {
        **op.brief(),
        **({"transport_warning": result_note} if result_note else {}),
        "path_parameters": op.path_param_hints(),
        "query_parameters": [
            {
                "name": p.name,
                "type": p.type,
                "required": p.required,
                "description": p.description,
                **(
                    {"contract": contract}
                    if (contract := spec.contract_for(op.operation_id, p.name))
                    else {}
                ),
            }
            for p in op.params
            if p.location == "query"
        ],
        "form_parameters": [{"name": p.name, "type": p.type, "required": p.required,
                             "description": p.description, "decoded_part_schema": spec.resolve(p.schema_ref, depth=schema_depth)}
                            for p in op.params if p.location == "formData"],
        "header_parameters": [{"name": p.name, "required": p.required}
                              for p in op.params if p.location == "header"],
        "fixed_query": dict(op.fixed_query),
        "body_fields": (body_fields := spec.body_fields(op.body_ref)),
        "wire_semantics": param_map.body_contract(op.operation_id),
        "query_data_contract": param_map.query_data_contract(
            [f["name"] for fields in body_fields.values() for f in fields]
        ),
        "body_schema": spec.resolve(op.body_ref, depth=schema_depth),
        "response_schema": spec.resolve(op.response_ref, depth=1),
        "uses_default_webshop": op.needs_webshop,
        "admin_gated": op.operation_id in param_map.ADMIN_GATED,
    }


# --------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------

@mcp.tool()
def optiply_call(
    operation_id: str,
    path_params: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    confirm: bool = False,
    dry_run: bool = False,
    files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Execute any Optiply API operation.

    Executes immediately. Customer approval is the calling agent's
    responsibility — get it before invoking this for anything where `risk` is
    not "read". Use optiply_describe_effect to build the approval prompt, and
    dry_run=True to preview the exact request without sending it. Every result
    carries a `risk` field and any `warning` worth surfacing.

    Webshop path parameters are filled from the bound tenant when omitted. A
    webshop UUID that differs from the binding is rejected, not honoured.
    """
    try:
        op = client().spec.get(operation_id)
        if op and op.mcp_blocker:
            raise OptiplyError(op.mcp_blocker)
        # No local filesystem paths or credentials enter file dispatch.
        encoded_files = [(f["field"], (f["filename"], base64.b64decode(f["content_base64"], validate=True),
                                       f.get("content_type", "application/octet-stream"))) for f in (files or [])]
        result = client().call(
            operation_id,
            path_params=path_params,
            query=query,
            body=body,
            confirm=confirm,
            dry_run=dry_run,
            files=encoded_files or None,
        )
        return result.to_dict()
    except Exception as exc:  # surfaced to the agent as a failed tool call
        _raise(exc)


# --------------------------------------------------------------------------
# Curated shortcuts — the ~10 operations agents reach for most often, wrapping
# optiply_call with the confirmed queryData.page envelope pre-built (see
# params.QUERY_DATA_CONTRACT) so an agent doesn't have to rediscover it.
# These are all reads. Writes stay behind optiply_call + optiply_describe_effect
# on purpose — no shortcut around the approval-disclosure flow for anything
# that mutates data.
# --------------------------------------------------------------------------

def _paged_list(operation_id: str, page: int, size: int) -> dict[str, Any]:
    try:
        result = client().call(operation_id, body={"queryData": {"page": {"size": size, "from": str(page)}}})
        return result.to_dict()
    except Exception as exc:
        _raise(exc)


@mcp.tool()
def optiply_list_suppliers(page: int = 0, size: int = 25) -> dict[str, Any]:
    """List suppliers for the bound webshop (SupplierService_findAll)."""
    return _paged_list("SupplierService_findAll", page, size)


@mcp.tool()
def optiply_list_webshop_products(page: int = 0, size: int = 25) -> dict[str, Any]:
    """List products for the bound webshop (WebshopProductService_findAll)."""
    return _paged_list("WebshopProductService_findAll", page, size)


@mcp.tool()
def optiply_list_supplier_products(page: int = 0, size: int = 25) -> dict[str, Any]:
    """List supplier-product links — pricing, MOQ, lead times — for the bound
    webshop (SupplierProductService_findAllSupplierProducts)."""
    return _paged_list("SupplierProductService_findAllSupplierProducts", page, size)


@mcp.tool()
def optiply_list_buy_order_concepts(page: int = 0, size: int = 25) -> dict[str, Any]:
    """List draft buy-order concepts awaiting a decision for the bound webshop
    (BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews)."""
    return _paged_list("BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews", page, size)


@mcp.tool()
def optiply_list_proposed_orders(page: int = 0, size: int = 25) -> dict[str, Any]:
    """List system-proposed buy orders for the bound webshop
    (ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews)."""
    return _paged_list("ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews", page, size)


@mcp.tool()
def optiply_list_promotions(page: int = 0, size: int = 25) -> dict[str, Any]:
    """List promotions for the bound webshop (PromotionServiceV2_findAll)."""
    return _paged_list("PromotionServiceV2_findAll", page, size)


@mcp.tool()
def optiply_list_product_issues() -> dict[str, Any]:
    """List data-quality issues (missing supplier links, pricing gaps, etc.)
    for products in the bound webshop (WebshopProductService_findProductsIssues)."""
    try:
        return client().call("WebshopProductService_findProductsIssues").to_dict()
    except Exception as exc:
        _raise(exc)


@mcp.tool()
def optiply_get_purchase_advice(webshop_product_uuid: str, order_moment_type: str | None = None) -> dict[str, Any]:
    """Get Optiply's purchase recommendation for one product in the bound
    webshop (ProposedBuyOrderServiceV2_findPurchaseAdvice). This is the core
    "what and how much should I buy" answer.

    order_moment_type: optional filter; call optiply_describe_operation on the
    underlying operation for its accepted values if unsure.
    """
    try:
        query = {"orderMomentType": order_moment_type} if order_moment_type else None
        result = client().call(
            "ProposedBuyOrderServiceV2_findPurchaseAdvice",
            path_params={"webshop_product_uuid": webshop_product_uuid},
            query=query,
        )
        return result.to_dict()
    except Exception as exc:
        _raise(exc)


@mcp.tool()
def optiply_get_stock_forecast(webshop_product_uuid: str, horizon: str | None = None) -> dict[str, Any]:
    """Get the projected stock time series for one product in the bound
    webshop (StockForecastService_GetProductStockForecastTimeSeries).

    horizon: optional time-window filter; call optiply_describe_operation on
    the underlying operation for its accepted values if unsure.
    """
    try:
        query = {"horizon": horizon} if horizon else None
        result = client().call(
            "StockForecastService_GetProductStockForecastTimeSeries",
            path_params={"webshop_product_uuid": webshop_product_uuid},
            query=query,
        )
        return result.to_dict()
    except Exception as exc:
        _raise(exc)


@mcp.tool()
def optiply_get_sales_history(webshop_product_uuid: str, filter: str | None = None) -> dict[str, Any]:
    """Get historical sales time series for one product in the bound webshop
    (SalesGraphService_FetchGraph).

    filter: optional time-window enum, e.g. "LAST_3_MONTHS". The accepted set
    is service-specific — do not reuse an enum value from a different graph
    service. Call optiply_describe_operation on the underlying operation to see
    the documented values if unsure.
    """
    try:
        query = {"filter": filter} if filter else None
        result = client().call(
            "SalesGraphService_FetchGraph",
            path_params={"webshop_product_uuid": webshop_product_uuid},
            query=query,
        )
        return result.to_dict()
    except Exception as exc:
        _raise(exc)


# --------------------------------------------------------------------------
# Session context — most operations are webshop-scoped
# --------------------------------------------------------------------------

@mcp.tool()
def optiply_list_webshops() -> dict[str, Any]:
    """List non-deleted webshops associated with the authenticated user identity.

    Discovery only: inclusion does not establish write permission or
    authorization for the current task. Use only a webshop explicitly identified
    by the user or already bound to the authorized task. If the tenant is
    ambiguous, ask; never select the first result or silently fall back to
    another webshop.
    """
    try:
        result = client().call("WebshopService_findAll").to_dict()
        result["note"] = (
            "Returns webshops associated with the authenticated identity. Listing is "
            "not authorization: a shared identity may span many tenants. If more than "
            "one is returned and the customer has not said which, ask before binding."
        )
        return result
    except Exception as exc:
        _raise(exc)


@mcp.tool()
def optiply_bind_webshop(webshop_uuid: str) -> dict[str, Any]:
    """Bind this session to one webshop so it can be omitted from later calls.

    Bind the webshop the customer is working in. If several were listed and the
    customer has not indicated which, ask before binding.
    """
    return client().bind_webshop(webshop_uuid, source="agent")


@mcp.tool()
def optiply_describe_effect(operation_id: str) -> dict[str, Any]:
    """What an operation will do, for building a customer-approval prompt.

    Returns the risk level, whether it mutates, the identifiers it needs and
    which body fields are required. Makes no request — call it to render an
    approval prompt before optiply_call.
    """
    effect = client().effect(operation_id)
    if "error" in effect:
        _fail(effect)
    return effect


@mcp.tool()
def optiply_audit_status() -> dict[str, Any]:
    """How well the read classifications are verified, and which are not.

    62 reads are source-supported. 15 more were live-tested against one real
    webshop: 14 confirmed working, 1 confirmed broken server-side (gRPC
    UNIMPLEMENTED) — `optiply_call` refuses that one pre-flight rather than
    spend a round trip on a call already known to fail. 4 operations remain
    genuinely unresolved for lack of a safe way to test them (either they take
    no webshop-scoping identifier, or the test environment had no matching
    record to exercise them with). See `live_verification` below.
    """
    from . import params as param_map

    return {
        **param_map.READ_VERIFICATION_SUMMARY,
        "unresolved_operations": sorted(param_map.UNVERIFIED_READS),
        "infrastructure_write_operations": sorted(param_map.INFRASTRUCTURE_EFFECTS),
        "live_verified_operations": dict(sorted(param_map.LIVE_READ_VERDICTS.items())),
    }


@mcp.tool()
def optiply_session_info() -> dict[str, Any]:
    """Report the base URL, bound webshop, and current permissions."""
    c = client()
    return {
        "base_url": c.base_url,
        "auth": c.auth_mode,
        "signed_in_as": getattr(c._tokens, "email", None) if c.auth_mode == "user_sign_in" else None,
        "bound_webshop_uuid": c.default_webshop_uuid,
        "bound_by": c.webshop_bound_by,
        "writes_enabled": c.allow_writes,
        "destructive_enabled": c.allow_destructive,
        "strict_tenant": c.strict_tenant,
        "sdk_confirmation_required": c.require_confirmation,
        "operations_available": len(c.spec),
    }


@mcp.tool()
def optiply_list_identifiers() -> dict[str, Any]:
    """Explain the identifier types this API uses and their canonical names.

    The spec spells the same identifier several ways and uses a bare `uuid` on
    45 routes where the meaning changes per endpoint. Use the canonical names
    listed here in optiply_call — they work on every route regardless of how
    the spec spells them. Note that some routes are misleading: for example
    `/api/account/v2/settings/{uuid}` takes an account UUID, not a settings one.
    """
    from . import params as param_map

    return {
        "identifiers": [
            {"canonical_name": e.key, "id_kind": e.id_kind, "means": e.label}
            for e in param_map.ENTITIES.values()
        ],
        "note": (
            "Always call optiply_describe_operation to see which identifiers a "
            "specific operation needs before calling it."
        ),
    }


def main() -> None:
    global _client
    parser = argparse.ArgumentParser(description="Optiply MCP server")
    parser.add_argument("--spec", default=os.environ.get("OPTIPLY_SPEC_PATH"))
    parser.add_argument("--base-url", default=os.environ.get("OPTIPLY_BASE_URL"))
    parser.add_argument("--webshop", default=os.environ.get("OPTIPLY_WEBSHOP_UUID"))
    parser.add_argument("--read-only", action="store_true",
                        help="Refuse all mutating operations.")
    parser.add_argument("--no-destructive", action="store_true",
                        help="Refuse deletes and externally-visible operations.")
    parser.add_argument("--require-confirmation", action="store_true",
                        help="Also require confirm=True on writes (agent normally owns this).")
    parser.add_argument("--strict-tenant", action="store_true", default=True,
                        help="Reject calls targeting a webshop other than the bound one.")
    parser.add_argument("--max-response-chars", type=int,
                        default=int(os.environ.get("OPTIPLY_MAX_RESPONSE_CHARS", DEFAULT_MAX_RESPONSE_CHARS)),
                        help="Serialized size above which a response's longest list is trimmed "
                             f"to what fits (default {DEFAULT_MAX_RESPONSE_CHARS}).")
    args = parser.parse_args()

    _client = OptiplyClient(
        spec_path=args.spec,
        base_url=args.base_url,
        default_webshop_uuid=args.webshop,
        allow_writes=not args.read_only,
        allow_destructive=not (args.read_only or args.no_destructive),
        require_confirmation=args.require_confirmation,
        strict_tenant=args.strict_tenant,
        max_response_chars=args.max_response_chars,
    )
    mcp.run()


if __name__ == "__main__":
    main()
