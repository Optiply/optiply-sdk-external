"""Canonical identifier model, risk classification, and wire-format contracts.

The production configuration is the external endpoint inventory. Reviewed
contracts are indexed; unresolved configured resources remain visible in the
catalog and prevent a full-parity verdict. Source evidence is not a live API
or identity compatibility guarantee. See UPDATING.md for candidate blockers.

The spec names the same identifier several different ways (`webshopUuid` on
most routes, `webshopUUID` on others) and uses a bare `{uuid}` on some routes
where the meaning changes per endpoint. This module resolves every path
parameter to an explicit entity, so callers deal with one stable snake_case
name per entity instead of the spec's spelling.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Entity:
    key: str            # canonical parameter name callers use
    label: str           # human description
    id_kind: str = "uuid"


ENTITIES: dict[str, Entity] = {
    "webshop": Entity("webshop_uuid", "The webshop (tenant) UUID"),
    "import": Entity("import_uuid", "An import UUID; not its webshop UUID"),
    "export_file": Entity("file_uuid", "An export file UUID"),
    "account": Entity("account_uuid", "A user account UUID"),
    "webshop_product": Entity("webshop_product_uuid", "A product as it exists in a webshop"),
    "supplier": Entity("supplier_uuid", "A supplier UUID"),
    "supplier_product": Entity("supplier_product_uuid", "A supplier-product link UUID"),
    "supplier_product_legacy": Entity(
        "supplier_product_id", "Legacy numeric supplier-product ID (not a UUID)", id_kind="numeric-id"
    ),
    "buy_order": Entity("buy_order_uuid", "A placed buy order UUID"),
    "buy_order_concept": Entity("buy_order_concept_uuid", "A draft/concept buy order UUID"),
    "promotion": Entity("promotion_uuid", "A promotion UUID"),
    "order_moment": Entity("order_moment_uuid", "An order moment UUID"),
    "assembly_product": Entity("assembly_product_uuid", "An assembly product UUID"),
    "order_session": Entity(
        "session_uuid",
        "An order editor session UUID; always from OrderEditorSessionServiceV2_generateSession, never hardcoded or reused",
    ),
    "simulation": Entity("simulation_uuid", "A simulator run UUID"),
    "embeddable": Entity("embeddable_id", "An embeddable ID", id_kind="id"),
    "persistence_key": Entity("key", "A persistence element key", id_kind="name"),
    "simulator_type": Entity("simulator_type", "A simulator type discriminator", id_kind="name"),
}

# Spec parameter name -> entity. Covers every unambiguously-named parameter,
# including both casings the gateway emits.
BY_NAME: dict[str, str] = {
    "webshopuuid": "webshop",
    "fileuuid": "export_file",
    "accountuuid": "account",
    "webshopproductuuid": "webshop_product",
    "productuuid": "webshop_product",  # /stock/.../webshop-product/{productUuid}
    "supplieruuid": "supplier",
    "supplierproductuuid": "supplier_product",
    "supplierproductid": "supplier_product_legacy",
    "buyorderuuid": "buy_order",
    "buyorderconceptuuid": "buy_order_concept",
    "promotionuuid": "promotion",
    "ordermomentuuid": "order_moment",
    "sessionuuid": "order_session",
    "embeddableid": "embeddable",
    "key": "persistence_key",
    "type": "simulator_type",
}

# Bare `{uuid}` routes. Taken from each parameter's own description where the
# spec supplies one, and from the route where it doesn't. Listed explicitly
# because path-shape inference gets several of these wrong. Filtered to the
# routes present in this SDK's curated operation set.
BY_PATH: dict[str, str] = {
    "/api/import/v1/{webshopUuid}/import/{uuid}": "import",
    "/api/import/v1/{webshopUuid}/import/{uuid}/retry": "import",
    "/api/product-import/v1/{webshopUuid}/import/{uuid}/errors": "import",
    "/api/supply-import/v1/{webshopUuid}/import/{uuid}/errors": "import",
    "/api/account/v2/account/{uuid}": "account",
    "/api/account/v2/{webshopUuid}/account/{uuid}/access": "account",
    "/api/account/v2/{webshopUuid}/account/{uuid}/roles/assign": "account",
    "/api/account/v2/{webshopUuid}/account/{uuid}/roles/revoke": "account",
    "/api/assembly-order/v1/{webshopUuid}/assembly-product/{uuid}": "assembly_product",
    "/api/assembly-order/v1/{webshopUuid}/assembly-product/{uuid}/units": "assembly_product",
    "/api/buy-order/v2/session/{uuid}": "order_session",
    "/api/buy-order/v2/slevel/supplier/{uuid}/trigger": "supplier",
    "/api/buy-order/v2/slevel/webshop-product/{uuid}/trigger": "webshop_product",
    "/api/buy-order/v2/slevel/webshop/{uuid}/trigger": "webshop",
    "/api/buy-order/v2/{webshopUuid}/concept/{uuid}": "buy_order_concept",
    "/api/buy-order/v2/{webshopUuid}/concept/{uuid}/available/products": "buy_order_concept",
    "/api/buy-order/v2/{webshopUuid}/concept/{uuid}/lines": "buy_order_concept",
    "/api/buy-order/v2/{webshopUuid}/concept/{uuid}/overview": "buy_order_concept",
    "/api/buy-order/v2/{webshopUuid}/concept/{uuid}/refresh-automation": "buy_order_concept",
    "/api/buy-order/v2/{webshopUuid}/session/{uuid}": "order_session",
    "/api/composed-assembly-order/v1/{webshopUuid}/concept/{uuid}/available/products": "buy_order_concept",
    "/api/composed-assembly-order/v1/{webshopUuid}/concept/{uuid}/lines": "buy_order_concept",
    "/api/forecast/v1/{webshopUuid}/webshop-product/{uuid}/stock": "webshop_product",
    "/api/products/v3/{webshopUuid}/product/{uuid}": "webshop_product",   # NOT a bare product
    "/api/products/v3/{webshopUuid}/product/{uuid}/available/predecessors": "webshop_product",
    "/api/products/v3/{webshopUuid}/product/{uuid}/compositions/composed": "webshop_product",
    "/api/products/v3/{webshopUuid}/product/{uuid}/compositions/parts": "webshop_product",
    "/api/promotion/v1/promotion/{uuid}": "promotion",
    "/api/promotion/v2/promotion/{uuid}": "promotion",
    "/api/promotion/v2/{webshopUuid}/promotion/{uuid}/webshop-products/delete": "promotion",
    "/api/promotion/v2/{webshopUuid}/promotions/webshop-product/{uuid}": "webshop_product",
    "/api/promotion/v2/{webshopUuid}/webshop-product/{uuid}/promotions/unassociated": "webshop_product",
    "/api/simulator/v1/{webshopUuid}/simulator/category-classification/simulation/{uuid}": "simulation",
    "/api/simulator/v1/{webshopUuid}/simulator/desired-service-level/simulation/{uuid}": "simulation",
    "/api/supply/v2/{webshopUuid}/supplier-product/{uuid}": "supplier_product",
    "/api/webshop/v1/webshop/{uuid}": "webshop",
}


def resolve(path: str, param_name: str) -> str | None:
    """Return the entity key a path parameter identifies, or None if unmapped."""
    lowered = param_name.lower().replace("_", "")
    if path == "/api/webshop/v1/webshop/{webshopId}/settings" and lowered == "webshopid":
        return "webshop"  # FE supplies webshopUUID under this exact misleading slot name.
    if lowered not in ("uuid", "id"):
        return BY_NAME.get(lowered)
    return BY_PATH.get(path)


def canonical_name(path: str, param_name: str) -> str:
    """The stable snake_case name callers should use for this parameter."""
    entity = resolve(path, param_name)
    return ENTITIES[entity].key if entity else param_name


def describe(path: str, param_name: str) -> dict[str, str | None]:
    entity = resolve(path, param_name)
    if entity is None:
        return {"canonical": param_name, "entity": None, "id_kind": "unknown", "means": ""}
    spec_entity = ENTITIES[entity]
    return {
        "canonical": spec_entity.key,
        "entity": entity,
        "id_kind": spec_entity.id_kind,
        "means": spec_entity.label,
    }


# ---------------------------------------------------------------------------
# Query-parameter contracts recovered from the frontend's own call sites —
# the export leaves these query params largely undocumented.
# ---------------------------------------------------------------------------
PARAM_CONTRACTS: dict[str, dict[str, dict[str, object]]] = {
    "SalesGraphService_FetchGraph": {
        "filter": {
            "values": ["LAST_MONTH", "LAST_3_MONTHS", "LAST_YEAR", "LAST_5_YEARS"],
            "source": "frontend UI values; server schema not fully verified",
            "note": (
                "LAST_5_YEARS is accepted here and by StockGraphService, but is absent "
                "from the legacy ProductGraphService enum. Do not carry enums between "
                "graph services."
            ),
        },
        "groupBy": {"source": "sent by the frontend alongside a calculated horizon"},
    },
    "SalesGraphService_Overview": {
        "filter": {
            "values": ["LAST_MONTH", "LAST_3_MONTHS", "LAST_YEAR", "LAST_5_YEARS"],
            "source": "frontend UI values; server schema not fully verified",
            "note": "Overview sends filter only — no groupBy or horizon.",
        },
    },
}

FILTER_STYLES = {
    "graph_enum": "Scalar query param from a fixed enum (see PARAM_CONTRACTS).",
    "list_query": "Query params, e.g. sortBy=updatedAt&order=asc&filter= (camelCase field, lowercase order).",
    "table_body": (
        "JSON body: queryData.filters {any_of, match, no_match} and "
        "queryData.sort_by [{field, order: ASC|DESC}]. Sort fields are endpoint-specific; "
        "no universal whitelist exists."
    ),
}


def param_contract(operation_id: str, param_name: str) -> dict[str, object] | None:
    return PARAM_CONTRACTS.get(operation_id, {}).get(param_name)


# Operations that are NOT reachable over REST. The concept-line editor uses a
# WebSocket channel (edit / BULK_EDIT messages), so an agent must not model
# line editing as an HTTP request.
NON_REST_NOTES: dict[str, str] = {
    "_concept_lines": (
        "Order-line editing is WebSocket-only: /manual, /concept/{draftUuid}, or /proposed "
        "under {base}/{webshopUuid}/edit/{sessionUuid}. Generate a fresh session per edit "
        "flow, never the read session. Send authenticated edit/BULK_EDIT messages; use "
        "REMOVED instead of quantity 0. Edits remain session-local until REST saves them: "
        "MANUAL create, CONCEPT update, or PROPOSED create, always with the editing sessionUuid. "
        "See order_line_editor in the operation body contract and ORDER_LINE_EDITING.md. "
        "Do not model line edits as HTTP calls."
    ),
}


# ---------------------------------------------------------------------------
# Risk classification overrides — corrections to the leading-verb/method
# heuristic, source- or live-verified.
# ---------------------------------------------------------------------------
RISK_OVERRIDES: dict[str, str] = {
    "Frontend_auth_v2_token_get": "destructive",
    # Shop-admin-gated user management. These change who can access a
    # customer's account — treat as destructive so an agent surfaces them
    # prominently in its approval prompt.
    "AccountService_assignAccountRoles": "destructive",
    "AccountService_revokeAccountRoles": "destructive",
    "AccountWebshopService_invite": "destructive",
    "AccountWebshopService_deleteInvite": "destructive",
    # Conservative: persistence is not proven for these exact handlers.
    # Classified write so an agent seeks approval rather than assuming a free read.
    "WebshopSimulatorService_SimulateCategoryClassification": "write",
    "WebshopSimulatorService_SimulateDesiredServiceLevel": "write",
    # Persist state despite read-ish names.
    "SupplierService_associateAccounts": "write",
    "AccountPersistenceSettingsService_ReplaceAccountPersistenceSettings": "write",
    "BuyOrderService_saveExportSettings": "write",
    # These convert a draft buy-order concept into an actual placed purchase
    # order with a supplier. None of their leading verbs ("place", "buy") are
    # recognized as destructive by the heuristic, but placing a real order is
    # an effect outside Optiply — comparable to emailing a supplier directly.
    "PurchaseServiceV2_placeOrder": "destructive",
    "PurchaseServiceV2_buyAndPlan": "destructive",
    "PurchaseServiceV2_buyManual": "destructive",
}

# Operations whose initiating UI is shop-admin or owner gated. Not an
# authorization boundary by itself — the backend enforces that — but a strong
# signal these do not belong in an ordinary customer-facing agent's toolset
# without the calling customer's admin explicitly approving.
ADMIN_GATED: set[str] = {
    "AccountService_assignAccountRoles",
    "AccountService_revokeAccountRoles",
    "AccountWebshopService_invite",
    "AccountWebshopService_deleteInvite",
}


# Operations requiring a "pAPIv2" token (confirmed by the dev team
# 2026-09-11) instead of the Auth0 client_credentials/bearer-token auth this
# SDK uses — every operation prefixed `Internal*` in the full API needs one.
# Empty here: every `Internal*`-prefixed operation was already excluded from
# this curated SDK's spec on provenance grounds (see CLAUDE.md) before this
# was known, so there's nothing in this SDK's 154 operations to gate. Kept
# for parity with the internal SDK's client.py, which checks this set.
PAPIV2_REQUIRED: set[str] = set()


# Operations with a newer preferred equivalent. Empty in this curated SDK —
# every legacy/deprioritized operation from the full API was excluded from
# this external subset entirely rather than kept-but-deprioritized.
DEPRIORITIZED: dict[str, dict[str, str]] = {}
LEGACY_OPERATIONS: dict[str, dict[str, str]] = {}

# Sort field names from a current POST-body list are not valid on the
# legacy list-query-parameter style, and no verified whitelist exists.
LEGACY_LIST_CONTRACT = (
    "list-query-parameters. Sort field names from the replacement POST body are "
    "not valid here, and no verified whitelist exists for this route."
)


def deprioritized(operation_id: str) -> dict[str, str] | None:
    return DEPRIORITIZED.get(operation_id)


def legacy_note(operation_id: str) -> dict[str, str] | None:
    return LEGACY_OPERATIONS.get(operation_id)


# ---------------------------------------------------------------------------
# Wire-level body semantics recovered from source and live verification.
# These cannot be derived from the swagger export alone.
#
# Key caution: a DTO @NotNull is NOT the same as a required JSON field.
# Converters supply defaults, and PATCH validators often inspect only the
# keys actually present. Omission, explicit null, zero, and reset markers are
# four distinct signals and are not interchangeable.
# ---------------------------------------------------------------------------
BODY_CONTRACTS: dict[str, dict[str, object]] = {
    "BuyOrderConceptServiceV2_create": {
        "task": {
            "name": "Save a proposed order as a draft",
            "frontend_payload": {
                "supplierUuid": "<proposed order uuid>",
                "orderType": "PROPOSED",
                "planningTrigger": False,
                "assembly": False,
                "orderMomentUuid": "<orderMoment.uuid from the proposed order overview>",
            },
            "body_rule": (
                "Send only fields declared by v2BuyOrderConceptServiceV2createBody. "
                "Do not add display or overview fields such as supplierName; unknown fields "
                "are silently ignored."
            ),
        },
        "order_type": {
            "allowed": ["CONCEPT", "PROPOSED", "MANUAL"],
            "default": "CONCEPT",
            "warning": (
                "This is the create body's orderType, not orderMoment.type. Never send "
                "REGULAR, REGULAR_PREPONED, LOST_SALES or BACKORDER as orderType."
            ),
            "observed_invalid_behavior": (
                "On acceptance, omitting orderType or sending an invalid value such as "
                "REGULAR returned HTTP 200 but created an empty CONCEPT-like draft."
            ),
        },
        "defaults": {
            "sessionUuid": "Omit to have the server generate a new UUID.",
            "factor": "Defaults to 1 only when neither factor nor containerSimulation is supplied.",
            "orderMomentUuid": "Optional; PROPOSED line copying also worked without it on acceptance.",
            "orderType": "CONCEPT.",
        },
        "result_check": (
            "Use the created draft overview's numberOfProducts and compare it with the source "
            "proposed order overview's numberOfProducts. A zero-product draft is a failure only "
            "when the source proposed order had products. Empty manual drafts and drafts copied "
            "from an empty proposed order are valid. Do not use "
            "BuyOrderConceptServiceV2_findConceptOrderLines for this check without a sessionUuid; "
            "that call returned HTTP 500 on acceptance."
        ),
        "source_order_immutability": (
            "Acceptance verification found that creating or deleting the draft did not change "
            "the proposed order."
        ),
        "note": (
            "For the PROPOSED task, supplierUuid is populated with the proposed order overview's "
            "uuid, which represents the supplier for a proposed overview. The frontend explicitly "
            "supplies planningTrigger, orderType and assembly."
        ),
        "confirmed": (
            "2026-09-10: create/delete round trip worked for an empty concept; that result did not "
            "verify proposed-line copying. 2026-09-24 acceptance verification used a proposed "
            "order with 27 products: orderType=PROPOSED copied 27 of 27 lines with or without "
            "orderMomentUuid and without sessionUuid. Missing orderType or invalid REGULAR silently "
            "created an empty draft; an unknown supplierName field was ignored. Every test draft "
            "was deleted, and creating/deleting drafts did not change the proposed order. This is "
            "acceptance evidence, not production-wide certification."
        ),
    },
    "SupplierService_update": {
        "semantics": {
            "name": "Optional to send, but must be non-blank when supplied.",
            "resetEmails": "Clears the email list. An ordinary empty list is dropped by the deserializer.",
        },
        "note": (
            "Partial PATCH, not a default-filled settings object. Omission, null, zero "
            "and reset markers each mean something different — do not substitute one "
            "for another."
        ),
        "confirmed": "Full write round trip (set, verify, revert, verify) confirmed working for the `name` field.",
    },
    "SupplierService_create": {
        "required": ["name"],
        "confirmed": "Create, verified via a direct read, then delete — full round trip confirmed working.",
    },
    "SupplierProductService_updateUsingUUID": {
        "preferred_supplier_switch": {
            "status": "temporary-workaround",
            "observed_at": "2026-12-07",
            "source": "Ricardo maintainer testing report, 2026-12-07; see ACCEPTANCE_CONTRACTS.md",
            "evidence_scope": "Operator-reported live test on one test webshop; no independent SDK replay or deployed service revision supplied. Not production-wide certification.",
            "condition": "Setting preferred: true on a supplier product when the same product already has a different preferred supplier product.",
            "write_rule": "Use SupplierProductService_updateUsingUUID per new preferred supplier product, not SupplierProductService_batchUpdateSupplierProducts, to switch the preferred supplier.",
            "single_update": "Set preferred: true on the new supplier product. The report says one update sets the new preferred link and unsets the old one; do not add a separate unset-old write.",
            "body_rule": "Resolve the numeric webshopId for the same tenant as the new supplier-product link; supply it in the single-update body and use that link UUID in the path. Path-only tenant binding cannot verify webshopId.",
            "batch_failure": "The report observed HTTP 500 INTERNAL_ERROR and no items written when a batch contains a preferred-supplier switch; one switch fails the whole batch. This is not a universal atomicity or no-write guarantee for other errors.",
            "batch_allowed": "Keep the batch endpoint for other fields. Setting preferred where the product has no preferred supplier product also worked in the report; do not mix a switch into such a batch.",
            "verification": "Read back both the new and previous supplier-product preferred flags after an authorized switch. Reconcile errors or unknown outcomes before retrying; no automatic split, fallback or retry.",
            "lift_when": "Keep this rule until Ricardo confirms the backend fix has shipped and Atlas reviews that evidence. No expiry date or fix shipment is established."
        },
        "semantics": {
            "webshopId": "Numeric webshop ID in the body, even though the path takes a UUID.",
        },
        "note": (
            "Editable fields are optional by presence. Explicit reset flags take "
            "precedence and map the corresponding property to null."
        ),
        "tenant_safety_gap": (
            "This route is /api/supply/v1/supplier/product/uuid/{uuid} — no webshopUuid path "
            "segment, so tenant-binding checks based on the path do not cover it. Correctness "
            "for the `webshopId` body field depends entirely on the caller resolving it "
            "correctly; the SDK cannot verify it belongs to the intended tenant."
        ),
        "confirmed": (
            "Full write round trip confirmed working for the `name` field. Verify with a "
            "direct single-record read, not a list — large page sizes are still subject to "
            "response truncation (see _truncated in the result)."
        ),
    },
    "SupplierProductService_create": {
        'caution': 'Uses numeric webshopId, supplierId and webshopProductId, not UUIDs; no webshop path binding. Resolve the correct tenant explicitly.',
        'response_contract': 'v1CreateSupplierProductResponse contains result (boolean), not an identifier. Reconcile with a scoped queryData.query lookup and verify the exact product/supplier pair. Do not assume recency order or that an absent item in a truncated list proves absence.',
        "existing_link": {
            "observed_at": "2026-12-16",
            "source": "Supply backend (database constraint), 2026-12-16; reads and the status update run live on the test webshop 2026-12-16; see docs/HISTORY.md",
            "rule": "A webshop product holds at most one non-deleted supplier product per supplier, enabled or disabled. A create for a product that already has one fails with HTTP 500 INTERNAL_ERROR, which does not name the existing link; a 500 has other causes too, so it alone does not show a duplicate.",
            "hidden_when_disabled": "SupplierProductService_findLinkedSupplierProducts, SupplierService_findSupplierLinkedSupplierProducts and SupplierProductService_findAllSupplierProducts leave disabled links out: a product missing from them can still hold a disabled link to the supplier.",
            "precheck": "Before proposing creates, read SupplierService_findDisconnectedWebshopProducts for the supplier: it lists the webshop products with no link to it, enabled or disabled, by the same numeric id the create's webshopProductId takes. Create only for products in that list; any other product is already linked to this supplier.",
            "already_linked": "Tell the customer the product is already linked to this supplier, possibly disabled. To enable a disabled link, SupplierProductService_updateUsingUUID takes status \"enabled\" (lower case; \"ENABLED\" is refused with 400 CONSTRAINT_ERROR) with the numeric webshopId, on that link's uuid, which the link lists above do not show. A link the webshop's integration created can be changed back by its next sync.",
            "lift_when": "Revise the rule's HTTP 500 sentence once the supply backend answers a duplicate create with a 4xx.",
        },
    },
    "SupplierProductService_batchUpdateSupplierProducts": {
        "preferred_supplier_switch": {
            "status": "temporary-workaround",
            "observed_at": "2026-12-07",
            "source": "Ricardo maintainer testing report, 2026-12-07; see ACCEPTANCE_CONTRACTS.md",
            "evidence_scope": "Operator-reported live test on one test webshop; no independent SDK replay or deployed service revision supplied. Not production-wide certification.",
            "condition": "Setting preferred: true on a supplier product when the same product already has a different preferred supplier product.",
            "write_rule": "Use SupplierProductService_updateUsingUUID per new preferred supplier product, not SupplierProductService_batchUpdateSupplierProducts, to switch the preferred supplier.",
            "single_update": "Set preferred: true on the new supplier product. The report says one update sets the new preferred link and unsets the old one; do not add a separate unset-old write.",
            "body_rule": "Resolve the numeric webshopId for the same tenant as the new supplier-product link; supply it in the single-update body and use that link UUID in the path. Path-only tenant binding cannot verify webshopId.",
            "batch_failure": "The report observed HTTP 500 INTERNAL_ERROR and no items written when a batch contains a preferred-supplier switch; one switch fails the whole batch. This is not a universal atomicity or no-write guarantee for other errors.",
            "batch_allowed": "Keep the batch endpoint for other fields. Setting preferred where the product has no preferred supplier product also worked in the report; do not mix a switch into such a batch.",
            "verification": "Read back both the new and previous supplier-product preferred flags after an authorized switch. Reconcile errors or unknown outcomes before retrying; no automatic split, fallback or retry.",
            "lift_when": "Keep this rule until Ricardo confirms the backend fix has shipped and Atlas reviews that evidence. No expiry date or fix shipment is established."
        },
        "caution": "Bulk update: use the temporary preferred-supplier switch rule below; other fields remain available.",
    },
    "PromotionServiceV2_create": {
        "required": ["webshopUUID", "name", "startDate", "endDate"],
        "semantics": {
            "name": "Non-blank, max 255 characters.",
            "enabled": "Defaults to false when settings are absent.",
            "entireShop": "Defaults to false when settings are absent.",
            "startDate/endDate": (
                "Past dates are accepted, e.g. to register a promotion that already ran "
                "(create, update and bulk update live-tested 2026-12-04)."
            ),
        },
        "note": "The server generates the promotion UUID — do not supply one.",
        "confirmed": (
            "Create, verified via a follow-up list read (settings.enabled correctly false "
            "by default, so a newly created promotion has no live pricing effect until "
            "explicitly enabled), then delete — full round trip confirmed working."
        ),
    },
    "PromotionService_delete": {
        'caution': 'Acceptance pass reported for this exact legacy v1 operation. That does not certify sibling operations or production behavior.',
    },
    "WebshopProductService_update": {
        "semantics": {
            "notes/sku/eanCode/articleCode/maximumStock (and likely other nullable fields)": (
                "To SET: {\"field\": {\"value\": <the value>}} — a bare value matching this "
                "operation's own swagger type (e.g. a bare string) fails `400 proto: syntax "
                "error ... unexpected token`. The swagger export is misleading here; the "
                "wrapper is required regardless of what the type declaration says. "
                "To CLEAR to true null: {\"field\": {\"null\": \"NULL_VALUE\"}} — the literal "
                "string \"NULL_VALUE\". Every other marker (bare `null`, `{\"value\": null}`, "
                "`{\"null\": \"true\"}`, `{\"null\": \"\"}`) either no-ops or fails — this exact "
                "string is the only one confirmed working."
            ),
        },
        "note": (
            "minimumStock uses a genuinely different underlying type on this endpoint than "
            "on WebshopProductService_multipleUpdate (source-confirmed handler divergence) — "
            "do not assume identical behavior between the single and batch endpoints for "
            "that field specifically. The \"NULL_VALUE\" marker above is confirmed for the "
            "single-update endpoint; not independently re-confirmed for minimumStock or for "
            "the batch endpoint's handling of that field."
        ),
        "confirmed": "Set and clear both confirmed working for `notes`, using the wrapper shapes above.",
    },
    "WebshopProductService_multipleUpdate": {
        "confirmed": (
            "Full round trip confirmed working via the batch endpoint for `notes`, using the "
            "same value/NULL_VALUE wrapper convention as the single-update endpoint. Not "
            "re-verified for minimumStock — see WebshopProductService_update's note on that "
            "field's handler divergence."
        ),
    },
    "OrderMomentService_update": {
        "confirmed": (
            "Full round trip (set true, verify, set false, verify) confirmed working for "
            "`skipped`. A non-skipped-moments list only contains non-skipped "
            "moments, so a record correctly disappears from that list while skipped=true — "
            "that's expected filtering, not a lost record."
        ),
    },
    "OrderMomentService_userManualReplanAgenda": {
        "confirmed": (
            "Confirmed working for an automatically managed supplier agenda — returns a "
            "timestamp confirming the replan was recorded. Recompute-style, not a destructive "
            "data change."
        ),
        "precondition": {
            "field": "supplier.agendaManagedManually",
            "database_column": "supplier.agenda_managed_manually",
            "required_value": False,
            "behavior": (
                "Do not call this operation when the supplier agenda is managed manually. The "
                "field belongs to the supplier, not to an order moment."
            ),
        },
        "manual_agenda_rejection": (
            "Source-confirmed 2026-09-28: the current backend guard runs before deleting unused "
            "order moments, inserting replacements, or recording the user-triggered replan. Its "
            "HTTP 500 message says nothing was done; treat that case as a no-op business "
            "precondition (the backend should expose FAILED_PRECONDITION/4xx), not as a server "
            "fault to retry. Raw 5xx message text is diagnostic-only and not customer-safe."
        ),
    },
    "BuyOrderService_update": {
        "confirmed": (
            "Full round trip confirmed working for `notes`, using the same value/NULL_VALUE "
            "wrapper convention as WebshopProductService_update — this convention generalizes "
            "across services, not just products."
        ),
    },
    "BuyOrderService_createBuyOrderLine": {
        "caution": (
            "Adds a line item to a real placed buy order — a structural change to a real "
            "purchase commitment. Not yet verified working. Reverting requires "
            "deleteBuyOrderLines to also work correctly, which is likewise unverified."
        ),
    },
    "BuyOrderService_deleteBuyOrderLines": {
        "caution": "Removes line items from a real placed buy order. Not yet verified working.",
    },
    "BuyOrderService_multipleBuyOrderLinesUpdate": {
        "caution": "Modifies real order line data in bulk. Not yet verified working.",
    },
    "BuyOrderService_replaceBuyOrderInvoiceMatch": {
        "caution": "Modifies real order/invoice matching data. Not yet verified working.",
    },
    "BuyOrderService_sendBuyOrderEmail": {
        "semantics": {
            "emailSettings": (
                "Required, but its own sub-fields (e.g. supplierEmails) being marked ALWAYS "
                "means required-if-emailSettings-is-present, not globally required — the "
                "same @NotNull-isn't-a-required-JSON-field pattern noted above."
            ),
            "emailSettings.template.language/subject/body/from": (
                "All optional strings. Not established whether omitting them falls back to "
                "a real default template (meaning a real email still goes out with default "
                "content) or fails."
            ),
        },
        "caution": (
            "This emails a real supplier. Do not call without explicit, in-the-moment "
            "customer approval naming the exact recipient. dry_run shows the request shape "
            "but not what template content the server would actually send."
        ),
    },
    "PurchaseServiceV2_placeOrder": {
        "semantics": {
            "supplierUuid": "Required — the only strictly required field.",
            "purchaseSettings.sessionUuid": (
                "Marked ALWAYS within purchaseSettings — implies this ties into a "
                "manual-order session flow, not a bare one-shot call."
            ),
        },
        "caution": (
            "emailSettings and purchaseSettings are both optional, meaning the core action "
            "(committing a draft order into a real placed purchase order) likely happens "
            "regardless of whether emailSettings is supplied — email-sending may be a "
            "separate concern layered on top, not gating the commitment itself. This is a "
            "reading of the schema, not independently traced behavior. Treat any call to "
            "this operation as irreversibly committing a real order by default."
        ),
    },
    "PurchaseServiceV2_buyAndPlan": {
        "caution": "Same shape and same caution as PurchaseServiceV2_placeOrder — see that entry.",
    },
    "PurchaseServiceV2_buyManual": {
        "caution": "Same shape and same caution as PurchaseServiceV2_placeOrder — see that entry.",
    },
    "DeliveryServiceV2_saveAndCompleteOrder": {
        "caution": (
            "Requires `deliveries` (real delivered-quantity data) and marks a real placed "
            "buy order as delivered/complete — a genuine business-status transition. No "
            "confirmed 'un-complete' path exists. Not yet verified working."
        ),
    },
    "DeliveryServiceV2_saveDeliveries": {
        "caution": "Same category and reasoning as saveAndCompleteOrder — see that entry.",
    },
    "AccountWebshopService_update": {
        "caution": (
            "Only optional field is `shopAdmin` (boolean) — grants/revokes shop-admin access "
            "for the named account. This changes a real person's permissions. Get explicit "
            "customer approval naming the exact account before calling."
        ),
    },
    "AccountWebshopService_requestWebshopAccess": {
        "caution": (
            "No webshop-scoping path parameter. Plausibly sends a real access-request "
            "notification. Not yet verified working."
        ),
    },
    "WebshopSimulatorService_BootstrapSimulator": {
        "caution": (
            "Plausibly starts a real, possibly long-running backend simulation job with "
            "unknown duration and completion signal. Not yet verified working."
        ),
    },
    "HubspotService_GenerateVisitorToken": {
        "confirmed": "Confirmed working — pure token generation, implicitly scoped to the calling identity via the auth token. Nothing to revert.",
    },
    "EmbeddableService_generateSecurityContext": {
        "confirmed": "Confirmed working — pure token generation, no observable persistent state change.",
    },
    "OrderEditorSessionServiceV2_generateSession": {
        "confirmed": (
            "Create/delete session lifecycle confirmed working. This backs the "
            "WebSocket-based order-line-editing flow — see NON_REST_NOTES; only the session "
            "lifecycle itself is a REST call, not line edits."
        ),
    },
    "AccountPersistenceSettingsService_ReplaceAccountPersistenceSettings": {
        "caution": (
            "Confirmed live against a real webshop: both payload shapes tried failed. "
            '{"key": ...} alone (the only field the export marks required) -> 400. '
            '{"key": ..., "info": [...]} (matching real existing data from '
            "FindAccountPersistenceSettings, and matching the frontend's own model shape "
            "exactly) -> 500. Only two shapes were tried — not confirmed broken for every "
            "input, but neither of the two most obvious ones works. Root cause unknown; one "
            "unconfirmed possibility is that `key` must already be registered via "
            "CreatePersistenceElement before Replace accepts it. No successful call achieved."
        ),
    },
    "WebshopService_create": {
        "caution": "Creates an entirely new webshop/tenant. Not yet verified working.",
    },
    "AccountService_update": {
        "caution": "Modifies a real account. Not yet verified working.",
    },
    "BillingService_GeneratePortalAccessToken": {
        "caution": (
            "Generates a real external billing-portal access token. Already classified "
            "destructive via the portal-session path rule. Not yet verified working."
        ),
    },
    "BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews": {
        "confirmed": (
            "Reconfirmed 2026-09-11 after a live 404 report: re-tested against a real webshop "
            "with the documented minimal body -> clean 200. Checked production gateway logs for "
            "this path over 7 days: dozens of calls across many distinct real webshops, all 200, "
            "zero 404s found. Not a flaky operation — a 404 here most likely means the calling "
            "identity doesn't actually have access to the webshopUuid used (this backend masks "
            "authorization failures as 404 rather than 403 elsewhere in the API too)."
        ),
    },
}


# Acceptance report received 2026-09-17; not an independent live replay.
# Reported passes are scoped observations, not production verification. Service
# outages confound negative observations; do not add KnownBroken verdicts here.
ACCEPTANCE_WRITE_REPORT = {
    'SupplierService_update': {"result": "reported-pass", "detail": 'minimumOrderValue round-tripped.'},
    'SupplierService_updateMultiple': {"result": "reported-pass", "detail": 'minimumOrderValue round-tripped; bulk shape reported confirmed; exact payload not supplied.'},
    'SupplierProductService_create': {"result": "reported-pass", "detail": 'Create succeeded; response was {"result": true}, without an identifier.'},
    'SupplierProductService_updateUsingUUID': {"result": "reported-pass", "detail": 'Update succeeded with numeric webshopId in body, despite the UUID path.'},
    'SupplierProductService_delete': {"result": "reported-pass", "detail": 'Delete succeeded; immediate same-pair recreation observation is inconclusive, not a verified residual constraint.'},
    'WebshopProductService_update': {"result": "reported-pass", "detail": 'price round-tripped.'},
    'WebshopProductService_multipleUpdate': {"result": "reported-pass", "detail": 'price round-tripped; bulk shape reported confirmed; exact payload not supplied.'},
    'PromotionServiceV2_create': {"result": "reported-pass", "detail": 'Create succeeded; notes persistence was not confirmed. One client timeout was followed by a read finding the created promotion.'},
    'PromotionServiceV2_update': {"result": "reported-pass", "detail": 'Passed on retest with notes wrapped as {"value": "..."}.'},
    'PromotionService_createPromotionWebshopProducts': {"result": "reported-pass", "detail": 'Passed; exact payload not supplied.'},
    'PromotionService_updatePromotionWebshopProducts': {"result": "reported-pass", "detail": 'Passed; exact payload not supplied.'},
    'PromotionService_deletePromotionWebshopProduct': {"result": "reported-pass", "detail": 'Passed.'},
    'PromotionService_delete': {"result": "reported-pass", "detail": 'Passed; do not infer failure from sibling legacy operations.'},
    'BuyOrderService_update': {"result": "blocked-not-tested", "detail": "No reachable real placed buy order in this run; no pass/fail verdict. Earlier evidence remains separately scoped."},
    'BuyOrderService_createBuyOrderLine': {"result": "blocked-not-tested", "detail": "No reachable real placed buy order in this run; no pass/fail verdict. Earlier evidence remains separately scoped."},
    'BuyOrderService_multipleBuyOrderLinesUpdate': {"result": "blocked-not-tested", "detail": "No reachable real placed buy order in this run; no pass/fail verdict. Earlier evidence remains separately scoped."},
    'BuyOrderService_deleteBuyOrderLines': {"result": "blocked-not-tested", "detail": "No reachable real placed buy order in this run; no pass/fail verdict. Earlier evidence remains separately scoped."},
}
for _operation, _observation in ACCEPTANCE_WRITE_REPORT.items():
    BODY_CONTRACTS.setdefault(_operation, {})["acceptance_report"] = {
        "received_at": "2026-09-17",
        "environment": "acceptance",
        "source": "Maintainer testing report; see ACCEPTANCE_CONTRACTS.md",
        "limitation": "Some services were down; negative results are inconclusive. Exact SDK and deployed service revisions were not supplied.",
        **_observation,
    }

BODY_CONTRACTS["PromotionServiceV2_create"]["notes_contract"] = (
    'Create notes is a plain string; update notes uses {"value": "..."}. '
    'Do not generalize wrapping by field name. A successful HTTP response is not '
    'proof notes persisted: read back the field. Reported notes:null is an '
    'inconclusive acceptance observation, not a confirmed drop-on-create defect.'
)
BODY_CONTRACTS["PromotionServiceV2_update"]["notes_contract"] = (
    'notes uses v1NullableStringValue, e.g. {"notes": {"value": "..."}}, '
    'unlike create. Bare strings may produce an opaque proto syntax error.'
)
BODY_CONTRACTS["BuyOrderService_update"]["notes_contract"] = (
    'notes uses v1NullableStringValue, e.g. {"notes": {"value": "..."}}. '
    'This acceptance run was blocked; do not treat a shape observation as a round-trip pass.'
)
BODY_CONTRACTS["SupplierProductService_delete"]["recreate_caution"] = (
    'Do not assume immediate delete/recreate safety. A reported same product/supplier '
    'pair recreation failure is outage-confounded; no residual database constraint '
    'or soft-delete cause is established. Read and reconcile before another mutation.'
)


# Seven-day SDK trace review received 2026-09-25. Static semantics were
# reconciled against buy-order backend ae789512 and frontend 4cc6ebad; HTTP
# outcomes and simulator limits remain scoped operator-reported live evidence.
TRACE_REVIEW_BODY_CONTRACTS: dict[str, dict[str, object]] = {
    "BuyOrderConceptServiceV2_findAllCompactBuyOrderConceptOverviews": {
        "compact_overview": {
            "required_filter": "PLANNED_DATE value or RangedValueFilter whose bounds are in one calendar year",
            "exemption": "NullFilter on ORDER_MOMENT_ID",
            "paging": "queryData.page is ignored/replaced; the backend fetches from=0, size=Short.MAX_VALUE",
            "cross_year": "Split ranges that cross a calendar year.",
        },
    },
    "ProposedBuyOrderServiceV2_findAllCompactProposedOrdersOverviews": {
        "compact_overview": {
            "required_filter": "PLANNED_DATE value or RangedValueFilter whose bounds are in one calendar year",
            "exemptions": ["NullFilter on ORDER_MOMENT_ID", "STATUS=UNPLANNED"],
            "paging": "queryData.page is ignored/replaced; the backend fetches from=0, size=Short.MAX_VALUE",
            "cross_year": "Split ranges that cross a calendar year.",
        },
    },
    "DeliveryServiceV2_findCompactDeliveryOverviews": {
        "compact_overview": {
            "required_filter": "EXPECTED_DELIVERY_DATE value or RangedValueFilter whose bounds are in one calendar year",
            "exemptions": [],
            "paging": "queryData.page is ignored/replaced; the backend fetches from=0, size=Short.MAX_VALUE",
            "cross_year": "Split ranges that cross a calendar year.",
        },
    },
    "BuyOrderConceptServiceV2_findConceptOrderLines": {
        "required": ["sessionUuid", "queryData"],
        "paging_note": (
            "Request queryData.page.size at most 25; from is the zero-based page index at that requested size "
            "(use size=25, from='0', '1', '2', ...), not an item offset or an index at the returned length. "
            "Stop on an empty page or once collected unique lines reach meta.page.totalElements; "
            "a short nonempty page is not a stop condition. If an empty page arrives before the total, "
            "report an incomplete read, never missing order lines. Operator-reported 2026-11-13: "
            "a 66-line draft returned 28 lines for requested size 50 or 201; size 25 returned 25+25+16. "
            "This observation is not a source-proven fixed backend cap. See line_read_paging for SDK truncation."
        ),
        "session_recipe": (
            "First call OrderEditorSessionServiceV2_generateSession with context orderType=CONCEPT, "
            "supplierUuid and buyOrderConceptUuid. The controller parses sessionUuid without a presence check."
        ),
    },
    "BuyOrderConceptServiceV2_findConceptOrderAvailableProducts": {
        "required": ["sessionUuid", "queryData"],
        "session_recipe": (
            "First call OrderEditorSessionServiceV2_generateSession with context orderType=CONCEPT, "
            "supplierUuid and buyOrderConceptUuid. The controller parses sessionUuid without a presence check."
        ),
    },
    "OrderEditorSessionServiceV2_generateSession": {
        "context_contract": {
            "CONCEPT": "supplierUuid and buyOrderConceptUuid are required; orderMomentUuid is optional.",
            "MANUAL": "supplierUuid is required.",
            "PROPOSED": "supplierUuid; include orderMomentUuid for the intended scheduled proposal.",
        },
    },
    "BuyOrderConceptServiceV2_create": {
        "manual_line_workflow": {
            "steps": [
                "Generate a MANUAL session with supplierUuid.",
                "Send authenticated edit messages to {base}/{webshopUuid}/edit/{sessionUuid}/manual.",
                "Create with orderType=MANUAL, sessionUuid, supplierUuid, planningTrigger=false and assembly=false.",
            ],
            "production_ws_base": "wss://app.optiply.com/api/buy-order/v1",
            "acceptance_ws_base": "wss://dashboard.acceptance.optiply.com/api/buy-order/edge",
            "edit": {"type": "edit", "token": "<JWT>", "data": {"status": "ADDED", "supplierProductUuid": "<uuid>", "quantity": 1}},
        },
        "numberOfProducts": "Counts total units (sum of positive line quantities), not distinct lines.",
    },
    "BuyOrderConceptServiceV2_update": {
        "defaults": {"orderType": "CONCEPT", "sessionUuid": "server generates one when omitted"},
        "semantics": {
            "planningTrigger": "Absent means no planning-trigger update; present false/true is persisted.",
            "factor/containerSimulation": (
                "Mutually exclusive. They recalculate/rebuild proposed lines only when orderType=PROPOSED; "
                "otherwise they do not adjust quantities from proposed lines."
            ),
            "supplierUuid": "Present on the wire but not read by the reviewed mapper.",
            "empty_body": "No intentional caller-visible field change; do not use {} as an update recipe.",
        },
        "response": "google.rpc.Status is an acknowledgement, not a changed-row count; read back intended fields.",
    },
    "PromotionServiceV2_create": {
        "dates": "startDate and endDate are plain YYYY-MM-DD strings, not ISO datetimes.",
        "tenant_field": "webshopUUID (exact casing)",
        "uplift_types": ["ABSOLUTE", "RELATIVE", "CLOSE_OUT"],
    },
    "PromotionServiceV2_update": {
        "dates": "startDate and endDate are plain YYYY-MM-DD strings, not ISO datetimes; send only when changing them.",
        "frontend_required": ["webshopUUID", "name", "enabled"],
        "uplift": {
            "increase_set": {"value": "integer"},
            "increase_clear": {"null": "NULL_VALUE"},
            "types": ["ABSOLUTE", "RELATIVE", "CLOSE_OUT"],
            "deprecated_flat_fields": (
                "The top-level `increase` and `upliftType` are deprecated server-side: QA, "
                "2026-09-29, live — a flat increase {\"value\": N} answers 400 and a flat "
                "increase/upliftType answers 500 \"deprecated\". Only the nested "
                "uplift: {\"increase\": {\"value\": N}, \"type\": ...} works. The SDK refuses "
                "the flat fields before sending."
            ),
            "warning": "A bare nested increase number does not match the nullable wrapper.",
        },
    },
    "PromotionService_createPromotionWebshopProducts": {
        "required_body_field": "products",
        "wrong_field": "promotionProducts is not read; unknown field names may be silently ignored.",
    },
    "DeliveryServiceV2_saveDeliveries": {
        "required": ["deliveries"],
        "deliveries": "One or more items; each delivered value must be a positive integer.",
        "delivered_semantics": "Quantity received in this receipt, not a running total; each call inserts receipt rows.",
    },
    "DeliveryServiceV2_saveAndCompleteOrder": {
        "optional_body": True,
        "deliveries": "May be omitted or empty; if supplied, delivered values are positive per-receipt quantities.",
        "effect": "An empty request can still complete the order. Read back order and line status.",
    },
    "BuyOrderService_createBuyOrderLine": {
        "buyOrderLine": {"price": "Must be > 0", "quantity": "Must be > 0", "webshopProductUuid": "required"},
    },
    "BuyOrderService_multipleBuyOrderLinesUpdate": {
        "lines": "Must contain 1 through 199 entries; 200 is rejected by the current validator.",
    },
    "WebshopSimulatorService_BootstrapSimulator": {
        "body": {},
        "sequence": "bootstrap {} -> simulate -> list active simulations",
    },
    "WebshopSimulatorService_SimulateDesiredServiceLevel": {
        "categories": {
            "simple": ["A", "B", "C"],
            "advanced": ["AX", "AY", "AZ", "BX", "BY", "BZ", "CX", "CY", "CZ"],
            "warning": "Advanced categorisation requires all nine entries; three produced a reported HTTP 500.",
        },
        "lifecycle": (
            "Use the active-list response uuid for delete, not the immediate simulate response uuid. "
            "At most three active simulations; reported to expire daily. What-if only: does not apply settings."
        ),
    },
    "WebshopSimulatorService_SimulateCategoryClassification": {
        "required": ["abc"],
        "optional": ["xyz"],
        "lifecycle": (
            "bootstrap {} -> simulate -> list; use the list response uuid for delete. "
            "At most three active simulations; reported to expire daily. What-if only: does not apply settings."
        ),
    },
    "SupplierService_update": {
        "replenishment_period_write_field": "replenishmentPeriodUserSpecified",
        "wrong_write_field": "userReplenishmentPeriod is read-side and is silently ignored in an update body.",
    },
}
for _operation, _contract in TRACE_REVIEW_BODY_CONTRACTS.items():
    BODY_CONTRACTS.setdefault(_operation, {}).update(_contract)


# Order-editor sessions. Verified live 2026-11-13 against the production API on
# the test webshop, with both SDK editions: generateSession answered 200 for
# MANUAL, CONCEPT and PROPOSED contexts and each generated session worked on
# every session-bound read. The API does NOT validate the value: a random or
# all-zero sessionUuid also answered 200 everywhere and read as an unedited
# session. A session does carry state: after one line was added to session A
# over the manual WebSocket, A's session products/overview showed that line
# (3 units, 37.23) while a fresh session B was empty, and passing A again
# returned the line again. So a hardcoded or reused sessionUuid silently
# carries another flow's edits into reads and into a concept created with it.
# Backend source (optiply-ms-buy-order-service OrderEditorSessionService):
# generateSession stores a random UUID plus session_metadata; delete removes
# the session's order_line_session_change rows; placing an order with
# purchaseSettings.sessionUuid triggers that delete. No expiry job was found.
# Source-reviewed 2026-11-15; runtime observations were operator-reported 2026-11-14.
# This is protocol guidance, not a WebSocket transport or authorization to mutate.
ORDER_LINE_EDITOR_CONTRACT: dict[str, object] = {
    "source": (
        "Optiply/optiply-ms-buy-order-service@e7fed0525711f823891d41a97e35b973b7069789: "
        "endpoints/interfaces/websocket handlers and model/request/*EditRequest; "
        "OrderEditorSessionService.upsertFromConcept/upsertFromProposed/bulkUpsert; "
        "BuyOrderConceptService.create/update. "
        "Optiply/optiply-frontend-v2@676d7c07411d2297482e9f021f466e9c064522e8: "
        "shared/components/orderlines/state/concept-orderlines.state.ts and proposed-orderlines.state.ts."
    ),
    "production_ws_base": "wss://app.optiply.com/api/buy-order/v1",
    "acceptance_ws_base": "wss://dashboard.acceptance.optiply.com/api/buy-order/edge",
    "channels": {
        "MANUAL": "/{webshopUuid}/edit/{sessionUuid}/manual",
        "CONCEPT": "/{webshopUuid}/edit/{sessionUuid}/concept/{draftUuid}[?orderMomentType=T]",
        "PROPOSED": "/{webshopUuid}/edit/{sessionUuid}/proposed[?orderMomentType=T]",
    },
    "edit": {
        "type": "edit", "token": "<JWT from caller's existing auth; never log>",
        "data": {"status": "EXISTING", "supplierProductUuid": "<uuid>", "quantity": 5},
    },
    "status": {"ADDED": "Add a product not on the order", "EXISTING": "Change an order line", "REMOVED": "Remove a line; omit quantity rather than sending zero"},
    "optional_single_fields": ["quantity", "price", "weight", "volume", "factor", "notBeingBought"],
    "validation": "Supplied quantity is a positive integer; weight, volume and factor positive; price nonnegative, at most two fractional digits. Backend lot rules also apply. Present-key validation is not a guarantee of reliable missing-key errors.",
    "channel_differences": "The app sends factor on proposed edits; concept/manual do not use it to scale lines. notBeingBought is snooze, not deletion; manual single edits reject notBeingBought=true. Do not infer identical behavior across channels.",
    "replies": {
        "concept": "[Buy Order Concept Line Added|Updated|Removed] order line ...",
        "proposed": "[Proposed Order Line Added|Updated|Removed] order line ...",
        "snooze": "notBeingBought=true can produce a Line Snoozed event instead.",
        "error": "Handled validation/lot errors produce a Line Error event with errorMessage; not every failure is guaranteed a structured reply.",
        "filtered": "A filtered-out resulting line produces no reply even after the session upsert. A receive timeout alone is not failure proof; read the editing session before deciding what happened, never blindly retry.",
        "quantity": 'Order-line response quantity is a JSON string, e.g. "5" (int64); request quantity is an integer.',
    },
    "bulk_edit": {
        "type": "BULK_EDIT", "token": "<JWT>",
        "data": {"status": "EXISTING", "orderLines": [{"supplierProductUuid": "<uuid>", "quantity": 5}]},
        "min_lines": 1, "max_lines": 200,
        "semantics": "One top-level status applies to every line; do not mix add/update/remove in one batch. Bulk line DTOs have quantity/price/weight/volume, not single-edit factor. Optional top-level notBeingBought applies to all lines.",
        "reply": "JSON object with type and status OK/FAILED; no per-line payloads. Handled errors can instead be Line Error with errorMessage. Read back lines, do not treat OK as a persisted draft.",
    },
    "persistence": "WebSocket edits stay in the session until a REST save using that exact sessionUuid. A fresh session reads the saved draft unchanged before save. After save read back with a separate fresh session to verify persistence.",
    "session_isolation": "Generate a fresh dedicated session for each edit flow, never the read session and never another flow's session. This external edition has no session-delete operation; do not place an order just to clean up. Placement with purchaseSettings.sessionUuid clears edits; otherwise abandon the session and never reuse it.",
    "runtime_evidence": "Operator-reported 2026-11-14 production test-webshop checks: quantity change, removal and addition persisted for concept update and proposed create; test drafts deleted, no orders placed. Not independently replayed by Atlas; not general production certification.",
    "scope": "Purchase-order editor only; not composed-assembly channels. Python call() remains REST-only; use an approved external WebSocket transport. No new live test, auth, retry or mutation approval is implied.",
}

ORDER_EDITOR_SESSION_CONTRACT: dict[str, object] = {
    "generate": (
        "Call OrderEditorSessionServiceV2_generateSession with "
        '{"context": {"orderType": ..., "supplierUuid": ..., ...}} and use the returned '
        "sessionUuid. This is the only valid source of a sessionUuid."
    ),
    "context_by_order_type": {
        "MANUAL": "supplierUuid (a new manual order for that supplier).",
        "CONCEPT": "supplierUuid and buyOrderConceptUuid; orderMomentUuid optional.",
        "PROPOSED": "supplierUuid; orderMomentUuid optional.",
    },
    "scope": (
        "Reads: one generated session can serve every session-bound read in a user "
        "session or conversation, across suppliers, drafts and order types (verified "
        "2026-11-13: a session generated for one supplier returned results identical to "
        "each order's own session). Edits: building a manual draft (WebSocket line edits, "
        "then BuyOrderConceptServiceV2_create with orderType=MANUAL), editing an existing "
        "CONCEPT draft, editing PROPOSED advice, or placing an order needs a fresh session "
        "dedicated to that order, never the read session, because the session keeps its "
        "line edits and a later create copies them. Generate a new session per "
        "conversation or run; the app generates one each time it opens an order editor."
    ),
    "never": (
        "Never hardcode, invent or copy a sessionUuid, never reuse one across "
        "conversations or runs, and never build a new draft in a session that already "
        "holds edits. The API accepts any UUID with 200, so a wrong value fails silently: an "
        "unknown UUID reads as a session with no edits (saved lines only), and a reused "
        "one carries the earlier flow's line edits into reads, create and update saves."
    ),
    "state": (
        "Session state is the line edits sent over the order-editor WebSocket "
        "(manual, concept and proposed flows; see order_line_editor and the save workflows). Reads "
        "of persisted proposed/draft lines return the same data with any fresh session."
    ),
    "cleanup": (
        "This edition has no session delete operation, like the app itself. Placing an "
        "order with purchaseSettings.sessionUuid clears the session's edits server-side; "
        "no expiry was found in the backend source, which is why one must never be reused."
    ),
    "verified": "2026-11-13, production API, test webshop, both SDK editions.",
}

# Every operation that takes a sessionUuid, where it goes, and which session
# context to generate for it. tests/test_order_editor_session.py fails when the
# spec gains a sessionUuid parameter or body field that is not listed here.
SESSION_BOUND_OPERATIONS: dict[str, dict[str, str]] = {
    "ManualOrderServiceV2_findManualOrderOverview": {"in": "path", "context": "MANUAL"},
    "ManualOrderServiceV2_findManualOrderSessionProducts": {"in": "path", "context": "MANUAL"},
    "ManualOrderServiceV2_findAvailableProducts": {"in": "body", "context": "MANUAL"},
    "ComposedAssemblyOrderService_findManualAssemblyOrderSessionProducts": {"in": "path", "context": "MANUAL"},
    "ComposedAssemblyOrderService_findManualAssemblyAvailableProducts": {"in": "body", "context": "MANUAL"},
    "BuyOrderConceptServiceV2_create": {
        "in": "body", "context": "MANUAL or PROPOSED",
        "note": "MANUAL creation copies the editing session's lines. A PROPOSED copy needs no "
                "session only when unedited; pass the dedicated PROPOSED sessionUuid to carry its edits.",
    },
    "BuyOrderConceptServiceV2_update": {"in": "body", "context": "CONCEPT"},
    "BuyOrderConceptServiceV2_findConceptOrderLines": {"in": "body", "context": "CONCEPT"},
    "BuyOrderConceptServiceV2_findConceptOrderAvailableProducts": {"in": "body", "context": "CONCEPT"},
    "BuyOrderConceptServiceV2_findBuyOrderConceptOverview": {"in": "query", "context": "CONCEPT"},
    "ComposedAssemblyOrderService_findConceptAssemblyOrderLines": {"in": "body", "context": "CONCEPT"},
    "ComposedAssemblyOrderService_findConceptAssemblyAvailableProducts": {"in": "body", "context": "CONCEPT"},
    "ProposedBuyOrderServiceV2_findProposedBuyOrderLines": {"in": "body", "context": "PROPOSED"},
    "ProposedBuyOrderServiceV2_findProposedBuyOrderAvailableProducts": {"in": "body", "context": "PROPOSED"},
    "ProposedBuyOrderServiceV2_findProposedBuyOrderOverview": {"in": "query", "context": "PROPOSED"},
    "ProposedBuyOrderServiceV2_estimateFillMyContainerReplenishmentPeriod": {"in": "query", "context": "PROPOSED"},
    "ComposedAssemblyOrderService_findProposedAssemblyOrderLines": {"in": "body", "context": "PROPOSED"},
    "ComposedAssemblyOrderService_findProposedAssemblyAvailableProducts": {"in": "body", "context": "PROPOSED"},
    "PurchaseServiceV2_placeOrder": {
        "in": "body.purchaseSettings", "context": "the session the order was edited in",
        "note": "Pass the session used for this order; placement clears its edits.",
    },
    "PurchaseServiceV2_buyAndPlan": {
        "in": "body.purchaseSettings", "context": "the session the order was edited in",
        "note": "Pass the session used for this order; placement clears its edits.",
    },
    "PurchaseServiceV2_buyManual": {
        "in": "body.purchaseSettings", "context": "MANUAL",
        "note": "Pass the manual session the lines were added in; placement clears its edits.",
    },
    "OrderEditorSessionServiceV2_update": {"in": "path (uuid)", "context": "the session to change"},
}


def session_contract(operation_id: str) -> dict[str, object] | None:
    """How to obtain and pass the sessionUuid for `operation_id`, or None."""
    if operation_id == "OrderEditorSessionServiceV2_generateSession":
        return dict(ORDER_EDITOR_SESSION_CONTRACT)
    bound = SESSION_BOUND_OPERATIONS.get(operation_id)
    if bound is None:
        return None
    return {
        "sessionUuid_in": bound["in"],
        "generate_with": (
            f'OrderEditorSessionServiceV2_generateSession, context orderType={bound["context"]}'
            if bound["context"] == "MANUAL or PROPOSED" or bound["context"] in ORDER_EDITOR_SESSION_CONTRACT["context_by_order_type"]  # type: ignore[operator]
            else f"the sessionUuid OrderEditorSessionServiceV2_generateSession returned for {bound['context']}"
        ),
        "context_fields": ({key: ORDER_EDITOR_SESSION_CONTRACT["context_by_order_type"][key] for key in ("MANUAL", "PROPOSED")} if bound["context"] == "MANUAL or PROPOSED" else ORDER_EDITOR_SESSION_CONTRACT["context_by_order_type"].get(bound["context"])),  # type: ignore[union-attr]
        **({"note": bound["note"]} if "note" in bound else {}),
        "rule": ORDER_EDITOR_SESSION_CONTRACT["never"],
        "scope": ORDER_EDITOR_SESSION_CONTRACT["scope"],
    }


for _operation in ("OrderEditorSessionServiceV2_generateSession", *SESSION_BOUND_OPERATIONS):
    BODY_CONTRACTS.setdefault(_operation, {})["order_editor_session"] = session_contract(_operation)


def body_contract(operation_id: str) -> dict[str, object] | None:
    return BODY_CONTRACTS.get(operation_id)


# Confirmed live across multiple backend services (supply, buy-order, account,
# promotion). `queryData.pageable` (Spring-style page/size) does NOT exist on
# the wire and always fails with CONSTRAINT_ERROR 1002 regardless of the value
# sent — the field the server reads is `queryData.page`, shaped like the
# `searchv1Page` definition (`size`, `from`, `pageById`).
#
# The doc comment "if no page is present, the first page will be retrieved
# with a max item size of 50" does NOT hold in practice: an empty
# `queryData: {}` or omitting `page` entirely still fails. `page` must be sent.
QUERY_DATA_CONTRACT: dict[str, object] = {
    "shape": {"queryData": {"page": {"size": "int", "from": "string (optional)", "pageById": "bool (optional)"}}},
    "wrong_shape_do_not_use": {"queryData": {"pageable": {"page": "...", "size": "..."}}},
    "note": (
        "page is required, not optional, despite the spec description. "
        "size must be > 0. from is a string page cursor (0-indexed), defaults to page 0. "
        "page.number is not in searchv1Page and must not be used to advance pages. "
        "Verify meta.page.current and record IDs; stop on repeated pages and respect client truncation."
    ),
    "max_page_size": {
        "SupplierService_findAll": "201 confirmed live (200 OK, 202 fails). Not verified for other operations.",
        "default": "unconfirmed for services other than SupplierService_findAll — do not assume 201 or 200 elsewhere without testing.",
    },
    "response_shape": {"meta": {"page": {"current": "string", "size": "int", "totalElements": "int | null"}}},
}


# Shared protocol is visible through the existing describe-operation/effect surfaces.
for _operation in (
    "OrderEditorSessionServiceV2_generateSession",
    "BuyOrderConceptServiceV2_create", "BuyOrderConceptServiceV2_update",
    "BuyOrderConceptServiceV2_findConceptOrderLines",
    "BuyOrderConceptServiceV2_findConceptOrderAvailableProducts",
    "ProposedBuyOrderServiceV2_findProposedBuyOrderLines",
    "ProposedBuyOrderServiceV2_findProposedBuyOrderAvailableProducts",
):
    BODY_CONTRACTS.setdefault(_operation, {})["order_line_editor"] = ORDER_LINE_EDITOR_CONTRACT

BODY_CONTRACTS["BuyOrderConceptServiceV2_update"]["draft_line_workflow"] = {
    "steps": [
        "Generate a fresh CONCEPT session with supplierUuid and buyOrderConceptUuid, never the read session.",
        "Send authenticated edit/BULK_EDIT messages on /concept/{draftUuid} using that sessionUuid.",
        "Save with BuyOrderConceptServiceV2_update on the existing draft, using the body below. The app updates before Place too.",
        "Read back saved lines in a separate fresh session. This edition has no session delete; abandon non-placement sessions, never reuse them.",
    ],
    "save_body": {"orderType": "CONCEPT", "sessionUuid": "<editing session>", "planningTrigger": "<current boolean>"},
    "placement": "Separate explicit approval: PurchaseServiceV2_placeOrder on the saved draft, purchaseSettings.sessionUuid = editing session. Do not place just to test a save.",
}
BODY_CONTRACTS["BuyOrderConceptServiceV2_create"]["proposed_line_workflow"] = {
    "steps": [
        "Get orderMoment.uuid from ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews for the intended supplier/proposal; do not invent it.",
        "Generate a fresh PROPOSED session with supplierUuid and that orderMomentUuid, never the read session.",
        "Read ProposedBuyOrderServiceV2_findProposedBuyOrderOverview with sessionUuid and orderMomentUuid query parameters; preserve current planningTrigger and factor.",
        "Send authenticated edit/BULK_EDIT messages on /proposed, using that sessionUuid; include factor on single proposed edits as the app does.",
        "Save with BuyOrderConceptServiceV2_create using the body below: the new draft contains advice plus the session edits, including additions/removals.",
        "Read back the returned draft in a fresh CONCEPT session. This edition has no session delete; abandon non-placement sessions, never reuse them.",
    ],
    "save_body": {"orderType": "PROPOSED", "sessionUuid": "<editing session>", "supplierUuid": "<supplier>", "orderMomentUuid": "<selected order moment>", "factor": 1, "planningTrigger": "<current boolean>", "assembly": False},
    "scope": "Purchase flow, assembly=false. factor=1 is the unscaled example, not a requirement to overwrite an existing adjustment. Preserve the selected factor; factor and containerSimulation are mutually exclusive.",
    "unedited_copy": "An unedited PROPOSED copy can omit sessionUuid; to carry session edits, supply it.",
    "placement": "Separate explicit approval: PurchaseServiceV2_placeOrder on the newly saved draft with purchaseSettings.sessionUuid = editing session. Save alone never places an order.",
}
BODY_CONTRACTS.setdefault("ProposedBuyOrderServiceV2_findProposedBuyOrderOverview", {})["order_moment_lookup"] = {
    "query": "Pass orderMomentUuid alongside sessionUuid to get the selected orderMoment. Without orderMomentUuid the overview returns orderMoment: null; do not interpret that as no scheduled proposal.",
    "source_operation": "ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews",
    "selection": "Use the matching list row's orderMoment.uuid, as the app does; keep the order-moment type distinct from the CONCEPT/PROPOSED session orderType.",
}

# Conservative traversal guidance, not a backend page-size validation limit.
# These six purchase reads delegate the requested from/size to SeekPagingStrategy.
# The production short-page observation applies only to findConceptOrderLines.
_ORDER_LINE_PAGING_READS = (
    "BuyOrderConceptServiceV2_findConceptOrderLines",
    "BuyOrderConceptServiceV2_findConceptOrderAvailableProducts",
    "ProposedBuyOrderServiceV2_findProposedBuyOrderLines",
    "ProposedBuyOrderServiceV2_findProposedBuyOrderAvailableProducts",
    "ManualOrderServiceV2_findManualOrderSessionProducts",
    "ManualOrderServiceV2_findAvailableProducts",
)
for _operation in _ORDER_LINE_PAGING_READS:
    BODY_CONTRACTS.setdefault(_operation, {})["line_read_paging"] = {
        "recommended_max_page_size": 25,
        "first_page": {"size": 25, "from": "0"},
        "next_page": "Keep the requested size fixed; from is the zero-based page index, increment by 1, not by returned row count.",
        "stop": "Stop on an empty page or when collected unique lines reach meta.page.totalElements. Do not stop on a short nonempty page.",
        "completeness": "An empty page before the reported total is an incomplete read, not evidence of missing order lines. Keep the same session, filters and ordering across pages; changed data is not a snapshot guarantee.",
        "sdk_truncation": "If data._truncated is present, obey its next_page size/from instead of blindly incrementing the original page index. If no continuation exists, treat the read as incomplete. A recommendation of 25 does not guarantee every payload fits the SDK response budget.",
        "evidence": "Requested from/size reach SeekPagingStrategy in pinned buy-order backend e7fed052. Operator-reported 2026-11-13 short pages and complete size-25 traversal apply only to concept lines; sibling short-page behavior has not been live-tested. No source-proven fixed 28-30 cap; composed-assembly reads are outside this trace.",
    }


_max_page_size = QUERY_DATA_CONTRACT["max_page_size"]
assert isinstance(_max_page_size, dict)
_max_page_size["buy-order service"] = (
    "Standard paged buy-order endpoints accept size 1..201 at the reviewed source revision. "
    "Compact overview endpoints ignore/replace page instead of paginating. "
    "For purchase-editor line/product reads use size at most 25 and line_read_paging; "
    "an accepted larger request size does not establish a complete page."
)


def query_data_contract(body_field_names: list[str]) -> dict[str, object] | None:
    """Return the confirmed queryData.page contract if this body takes one."""
    return QUERY_DATA_CONTRACT if "queryData" in body_field_names else None


# ---------------------------------------------------------------------------
# Verification, kept SEPARATE from risk.
#
# `risk` answers: does this change business data (orders, suppliers, products,
# promotions, access)? `verification` answers: how well is that established?
# ---------------------------------------------------------------------------

from . import read_audit

INFRASTRUCTURE_EFFECTS: dict[str, str] = dict(read_audit.INFRASTRUCTURE_WRITE)

# Live-call verdicts for reads that had no established backing implementation
# in source review, recovered by actually calling them against the production
# API. Scope: restricted to one approved test webshop, read-only.
LIVE_READ_VERDICTS: dict[str, dict[str, str]] = {
    "AccountPersistenceSettingsService_FindAccountPersistenceSettings": {
        "verdict": "live-confirmed", "detail": "200, returns persistenceSettings."},
    "EmbeddableService_findAll": {
        "verdict": "live-confirmed", "detail": "200, returns embeddableIds."},
    "RetoolService_findAllWorkflows": {
        "verdict": "live-confirmed", "detail": "200, webshop-scoped."},
    "WebshopMetricsService_GetWebshopMetricsBaseLine": {
        "verdict": "live-confirmed", "detail": "200."},
    "WebshopSimulatorService_FindAllCategoryClassificationsActiveSimulations": {
        "verdict": "live-confirmed", "detail": "200."},
    "WebshopSimulatorService_FindAllDesiredServiceLevelActiveSimulations": {
        "verdict": "live-confirmed", "detail": "200."},
    "SalesGraphService_FetchGraph": {
        "verdict": "live-confirmed", "detail": "200, called with default filter (no explicit enum)."},
    "SalesGraphService_Overview": {
        "verdict": "live-confirmed", "detail": "200."},
    "StockForecastService_GetProductStockForecastTimeSeries": {
        "verdict": "live-confirmed", "detail": "200. The bare `uuid` path parameter is a webshop_product_uuid."},
    "ComposedAssemblyOrderService_findManualAssemblyAvailableProducts": {
        "verdict": "live-confirmed", "detail": "200, even with an all-zero placeholder sessionUuid: the API does not validate it, so a 200 does not prove a valid session. Use a generated session (ORDER_EDITOR_SESSION_CONTRACT)."},
    "ComposedAssemblyOrderService_findProposedAssemblyAvailableProducts": {
        "verdict": "live-confirmed", "detail": "200."},
    "ComposedAssemblyOrderService_findProposedAssemblyOrderLines": {
        "verdict": "live-confirmed", "detail": "200."},
    "ComposedAssemblyOrderService_findDeliveryAssemblyOrderLines": {
        "verdict": "live-confirmed", "detail": "200, called with a real buy_order_uuid."},
    "ComposedAssemblyOrderService_findUndeliveredAssemblyOrderLines": {
        "verdict": "live-confirmed", "detail": "200, same buy_order_uuid."},
}

LIVE_VERIFICATION_META = {
    "scope": "Live verification was performed against one approved test webshop, read-only "
             "and reversible-write calls only.",
}

UNVERIFIED_READS: set[str] = set(read_audit.UNRESOLVED) - set(LIVE_READ_VERDICTS)

READ_VERIFICATION_SUMMARY = {
    "source_supported": len(read_audit.CERTIFIED_READS),
    "infrastructure_effects": len(read_audit.INFRASTRUCTURE_WRITE),
    "live_verified": len(LIVE_READ_VERDICTS),
    "live_verified_broken": sum(1 for v in LIVE_READ_VERDICTS.values() if v["verdict"] == "live-broken"),
    "unresolved": len(UNVERIFIED_READS),
    "audit_date": read_audit.AUDIT_DATE,
    "expires": read_audit.AUDIT_EXPIRES,
    "live_verification": LIVE_VERIFICATION_META,
    "caveat": (
        "No row is production-verified across arbitrary tenants/inputs, and none is marked "
        "customer-safe. read_supported means a handler trace supports a normal-request read — "
        "not proof of deployed routing, middleware, authorization or safe exposure. "
        "live-confirmed/live-broken mean an actual call was made against one real webshop; "
        "that generalizes further than a source trace but was not checked against every "
        "tenant or input shape."
    ),
}

TOTAL_OPERATIONS = 154
NEVER_AUDITED_COUNT = TOTAL_OPERATIONS - READ_VERIFICATION_SUMMARY["source_supported"] - len(RISK_OVERRIDES) - READ_VERIFICATION_SUMMARY["live_verified"] - READ_VERIFICATION_SUMMARY["unresolved"]


def side_effects(operation_id: str) -> str | None:
    return INFRASTRUCTURE_EFFECTS.get(operation_id)


# Owner-directed dispatch of an operation whose live verdict is broken. Empty
# since 2026-11-16: the one entry (the delivery-issues read) left the surface
# because the FE production build does not call it (OPERATOR_SCOPE.md).
OPERATOR_DISPATCH_OVERRIDES: dict[str, str] = {}


# What each verification() value means, for anyone reading an operation's
# verification (describe_operation, the published reference).
VERIFICATION_LEVELS: dict[str, str] = {
    "live-confirmed": "Called against a real webshop and behaved as described; not checked for every input.",
    "live-broken": "Called against a real webshop and did not behave as described.",
    "source-verified": "Its effect was confirmed by reading the backend source.",
    "read-supported": "The backend source supports it as a read; not yet proven against arbitrary inputs.",
    "infrastructure-write": "A read that can also write to an internal cache; it does not change your business data.",
    "unresolved": "Its backend implementation could not be confirmed.",
    "not-audited": "Not yet audited against the backend source.",
    "operator-enabled": "Enabled by the owner although a live check found a problem.",
}


def verification(operation_id: str) -> str:
    """How well this operation's classification is established.

    Distinct from `risk`, which says what an operation does. `live-confirmed`/
    `live-broken` outrank the source audit where both exist, because they come
    from an actual call.
    """
    if operation_id in OPERATOR_DISPATCH_OVERRIDES:
        return "operator-enabled"
    if operation_id in LIVE_READ_VERDICTS:
        return LIVE_READ_VERDICTS[operation_id]["verdict"]
    if operation_id in read_audit.UNRESOLVED:
        return "unresolved"
    if operation_id in read_audit.INFRASTRUCTURE_WRITE:
        return "infrastructure-write"
    if operation_id in read_audit.CERTIFIED_READS:
        return "read-supported"
    if operation_id in RISK_OVERRIDES:
        return "source-verified"
    return "not-audited"


def audit_gap(operation_id: str) -> str | None:
    if operation_id in OPERATOR_DISPATCH_OVERRIDES:
        return OPERATOR_DISPATCH_OVERRIDES[operation_id]
    if operation_id in LIVE_READ_VERDICTS:
        return LIVE_READ_VERDICTS[operation_id]["detail"]
    return read_audit.UNRESOLVED.get(operation_id)
