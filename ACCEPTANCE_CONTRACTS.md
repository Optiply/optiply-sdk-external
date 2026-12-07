# Acceptance write contracts and reconciliation

Owner: Atlas. Audience: SDK maintainers and consuming agents; not HelpSite.
Reports received: 2026-09-17 and 2026-09-24. Environment: acceptance. The
2026-09-24 proposed-order-to-draft report includes the source count, payload variants
and cleanup outcome but not the exact test time, SDK commit, deployed service revisions
or full request/response captures. The 2026-09-17 report likewise omitted those details.
Source: maintainer/operator direct testing reports, reviewed against this repository's
`api_swagger.json`, `optiply/client.py` and `optiply/params.py`.
Confidence: high for cited static shapes and the scoped 2026-09-24 observed behavior;
reported-only for acceptance outcomes. Some services were down during the 2026-09-17
run. Treat its negative observations as inconclusive/possible false positives, not
confirmed backend defects. No production replay is claimed.

## Operation-specific rules

### Task: Save a proposed order as a draft

Call `BuyOrderConceptServiceV2_create` with the frontend-shaped body below. The
`proposed order uuid` is the proposed overview's `order.uuid`; for proposed
overviews that UUID represents the supplier. Send only fields declared by
`v2BuyOrderConceptServiceV2createBody`:

```json
{
  "supplierUuid": "<proposed order uuid>",
  "orderType": "PROPOSED",
  "planningTrigger": false,
  "assembly": false,
  "orderMomentUuid": "<orderMoment.uuid from the proposed order overview>"
}
```

`orderMomentUuid` is optional for copying, and `sessionUuid` can be omitted. The
allowed create-body `orderType` values are `CONCEPT | PROPOSED | MANUAL`; the
default is `CONCEPT`. This field is **not** `orderMoment.type`, whose values are
`REGULAR | REGULAR_PREPONED | LOST_SALES | BACKORDER`. On acceptance,
`orderType: "PROPOSED"` copied all 27 of 27 source lines with or without
`orderMomentUuid` and without `sessionUuid`. A missing `orderType`, or invalid
`"REGULAR"`, returned HTTP 200 but produced an empty, CONCEPT-like draft.
Unknown fields such as `supplierName` were silently ignored, so do not copy
presentation/overview fields into the body.

Verify through the draft overview: compare its `numberOfProducts` with the source
proposed overview's `numberOfProducts`. Zero products is a failure only when the
source proposed order had products. Empty manual drafts and drafts from an empty
proposed order are valid. `BuyOrderConceptServiceV2_findConceptOrderLines`
returned HTTP 500 without `sessionUuid` on acceptance, so it is not the check for
this sessionless flow. Creating or deleting each test draft did not change the
proposed order, and every test draft was deleted. Observed on acceptance on
2026-09-24; this is not production-wide certification.

- `PromotionServiceV2_create.notes` is a plain string (`apiv2CreateRequest`).
  `PromotionServiceV2_update.notes` and `BuyOrderService_update.notes` instead use
  `v1NullableStringValue`: `{"notes": {"value": "..."}}`. Inspect the operation,
  not just the field name. Bare strings on these updates can yield `proto: syntax error`.
  No global wrapper conversion is appropriate. The report does not establish new
  null-clearing semantics or every field's behavior.
- `SupplierProductService_updateUsingUUID` still needs numeric `webshopId` in its
  body. A supplier-product UUID does not replace the tenant identifier; the lack
  of a webshop path means path-based strict tenant binding cannot verify that body ID.
- The v1 full-object supplier-product batch update (reported PASS on 2026-09-17)
  left the SDK on 2026-11-16: the web app never sends it. Use
  `SupplierProductService_batchUpdateSupplierProducts` for bulk changes.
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

## Temporary rule: switch a product's preferred supplier (2026-12-07)

To change which supplier product is preferred, use
`SupplierProductService_updateUsingUUID` **per new preferred supplier product**, not
`SupplierProductService_batchUpdateSupplierProducts`. Set `preferred: true` on the
new link. The reported single call sets it and unsets the previous preferred link;
do not add a separate unset-old write. Keep the required numeric `webshopId` in the
body, resolved for the same tenant as the new supplier-product link, and that
link UUID in the path. Path-only tenant binding cannot verify this body tenant ID.

Ricardo's 2026-12-07 live testing report on one test webshop observed HTTP 500
`INTERNAL_ERROR` from `PATCH /api/supply/v2/{webshopUuid}/supplier-products/update`
when any item sets `preferred: true` while the same product has a different preferred
supplier product. No items were written in that reported batch, so one switch failed
all items. Ricardo reported the backend bug to the supply team. This is scoped
operator testimony, not an independent SDK replay, deployed-revision proof, or a
universal transaction/rollback guarantee for all failures.

Keep the batch endpoint for other fields. The report also says setting preferred
where the product has none works; do not mix a switch into an otherwise safe batch.
After an authorized single switch, directly read both links and verify the new one
is preferred and the old one is not. Reconcile failures before retrying. The SDK
only discloses this guidance: it does not automatically split batches, retry writes
or silently fall back to another endpoint, and caller approval remains required.

This temporary workaround stays active until Ricardo confirms the backend fix has
shipped and Atlas reviews the evidence. No fix shipment or expiry date is claimed.
