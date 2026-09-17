# Acceptance write contracts and reconciliation

Owner: Atlas. Audience: SDK maintainers and consuming agents; not HelpSite.
Report received: 2026-09-17. Environment: acceptance. Exact test time, SDK commit,
deployed service revisions and full request/response captures were not supplied.
Source: maintainer's direct testing report, reviewed against this repository's
unchanged `api_swagger.json`, `optiply/client.py` and `optiply/params.py`.
Confidence: high for cited static shapes; reported-only for acceptance outcomes.
Some services were down. Treat negative observations as inconclusive/possible false
positives, not confirmed backend defects. No production or new live replay is claimed.

## Operation-specific rules

- `PromotionServiceV2_create.notes` is a plain string (`apiv2CreateRequest`).
  `PromotionServiceV2_update.notes` and `BuyOrderService_update.notes` instead use
  `v1NullableStringValue`: `{"notes": {"value": "..."}}`. Inspect the operation,
  not just the field name. Bare strings on these updates can yield `proto: syntax error`.
  No global wrapper conversion is appropriate. The report does not establish new
  null-clearing semantics or every field's behavior.
- `SupplierProductService_updateUsingUUID` still needs numeric `webshopId` in its
  body. A supplier-product UUID does not replace the tenant identifier; the lack
  of a webshop path means path-based strict tenant binding cannot verify that body ID.
- `SupplierProductService_multipleUpdate`: schema is `webshopId` plus `products[]`
  of `apiv1SupplierProduct`, not the single-record patch DTO. Retest passed with
  full objects. The exact minimal valid field set was not supplied: do not invent
  required fields or fill missing business values with defaults. Read current
  objects, preserve unrelated fields and submit only explicitly intended changes.
- `SupplierProductService_create`: `v1CreateSupplierProductResponse` exposes only
  boolean `result`; do not expect a created identifier. A scoped keyword lookup via
  `queryData.query` worked in the report. It is a reconciliation option, not proof
  it is the only lookup mechanism. Match the intended product/supplier pair and
  resolve ambiguity before another write; default listing/recency is not a guarantee.
- HTTP 200 is not field-persistence proof. Promotion create reportedly returned a
  record with `notes: null` despite supplied notes. Read back the exact fields;
  this is not yet a confirmed silent-drop defect.
- Timeout/transport failure on a mutation means **write outcome unknown**, not
  failure or success. The report found a created promotion after a 45-second
  timeout. This client already does not retry timeouts, 429s or 5xx automatically;
  only its existing 401 authentication refresh path retries. Transport errors now
  disclose `outcome: unknown` and `retry_safe: false` through `OptiplyError.body`
  and MCP error output. Read/reconcile before retrying. Do not add blind retries,
  assume idempotency or create a second object merely because no ID was returned.
- Pagination is `queryData.page = {"size": 100, "from": "1"}` for page-number
  mode; `page.number` is not in `searchv1Page`. `pageById` changes `from` to an
  inclusive ID cursor. Check returned `meta.page.current`, record identities and
  client truncation; repeated pages do not establish complete coverage. The report's
  100-success/500-rejection does **not** establish a maximum of 100, especially
  with unhealthy services. Use a modest working size; do not add a global cap.
- Successful delete does not certify immediate same-pair recreation. The reported
  same `(webshopProduct, supplier)` pair failed to recreate while a different
  product succeeded. This is inconclusive under the outage caveat; do not label a
  residual constraint, soft delete, uniqueness bug or retry delay as established.

## Acceptance outcome matrix

These are report dispositions, not new production `live-confirmed`/`live-broken`
flags. A pass covers only the reported operation/fields, not every possible input.

- `SupplierService_update` — reported PASS. minimumOrderValue round-tripped.
- `SupplierService_updateMultiple` — reported PASS. minimumOrderValue round-tripped; bulk shape reported confirmed; exact payload not supplied.
- `SupplierProductService_create` — reported PASS. Create succeeded; response was {"result": true}, without an identifier.
- `SupplierProductService_updateUsingUUID` — reported PASS. Update succeeded with numeric webshopId in body, despite the UUID path.
- `SupplierProductService_multipleUpdate` — reported PASS. Passed on retest with full object shape rather than partial patch; exact successful payload not supplied.
- `SupplierProductService_delete` — reported PASS. Delete succeeded; immediate same-pair recreation observation is inconclusive, not a verified residual constraint.
- `WebshopProductService_update` — reported PASS. price round-tripped.
- `WebshopProductService_multipleUpdate` — reported PASS. price round-tripped; bulk shape reported confirmed; exact payload not supplied.
- `PromotionServiceV2_create` — reported PASS. Create succeeded; notes persistence was not confirmed. One client timeout was followed by a read finding the created promotion.
- `PromotionServiceV2_update` — reported PASS. Passed on retest with notes wrapped as {"value": "..."}.
- `PromotionService_createPromotionWebshopProducts` — reported PASS. Passed; exact payload not supplied.
- `PromotionService_updatePromotionWebshopProducts` — reported PASS. Passed; exact payload not supplied.
- `PromotionService_deletePromotionWebshopProduct` — reported PASS. Passed.
- `PromotionService_delete` — reported PASS. Passed; do not infer failure from sibling legacy operations.
- `BuyOrderService_update` — BLOCKED / not tested in this run: no reachable placed buy order.
- `BuyOrderService_createBuyOrderLine` — BLOCKED / not tested in this run: no reachable placed buy order.
- `BuyOrderService_multipleBuyOrderLinesUpdate` — BLOCKED / not tested in this run: no reachable placed buy order.
- `BuyOrderService_deleteBuyOrderLines` — BLOCKED / not tested in this run: no reachable placed buy order.

Earlier separately scoped buy-order update evidence remains historical; this run
neither invalidates it nor verifies buy-order writes in acceptance. Do not place a
real order solely to unblock tests. Service owners/Morph own healthy-environment
reproduction of the unresolved observations using an explicitly approved fixture.
The local offline tests check request construction, evidence scoping, descriptions
and no-retry behavior; they do not execute business writes or prove deployed parity.
