# Order-line editing: manual, draft and proposed purchase orders

Audience: SDK consumers and maintainers, not customer HelpSite. Source reviewed
2026-11-15. Runtime checks below were reported by the operator on 2026-11-14;
Atlas did not replay them. This is protocol guidance: SDK `call()` and MCP
`optiply_call` are REST-only, not WebSocket clients. Use your approved WebSocket
transport and existing authentication. Never log tokens or send credentials here.
All mutations and especially placement still need the caller's scoped approval.

## Connect and edit

Generate a **fresh dedicated editing session**, never your read session, via
`OrderEditorSessionServiceV2_generateSession`. The request is
`{"context":{"orderType":"CONCEPT","supplierUuid":"<supplier>","buyOrderConceptUuid":"<draft>"}}`
for an existing draft. MANUAL uses `orderType: MANUAL` and supplierUuid;
PROPOSED uses `orderType: PROPOSED`, supplierUuid and the selected orderMomentUuid.
Never invent a UUID just because the API accepts it, and never reuse another flow's session.

Production base: `wss://app.optiply.com/api/buy-order/v1`.
Acceptance base: `wss://dashboard.acceptance.optiply.com/api/buy-order/edge`.
Use the environment matching your token. Append one channel:

- MANUAL: `/{webshopUuid}/edit/{sessionUuid}/manual`
- CONCEPT: `/{webshopUuid}/edit/{sessionUuid}/concept/{draftUuid}`
- PROPOSED: `/{webshopUuid}/edit/{sessionUuid}/proposed`

Concept/proposed can append `?orderMomentType=T` for the selected order-moment
**type**, not its UUID and not session orderType; omission defaults to REGULAR.
The bases above are for purchases, not composed-assembly sockets.

Each single edit carries authentication in the message:

```json
{"type":"edit","token":"<JWT>","data":{"status":"EXISTING","supplierProductUuid":"<supplier-product>","quantity":5}}
```

- `ADDED`: product not already on the order; send selected quantity.
- `EXISTING`: change a line already on the order.
- `REMOVED`: remove it; omit quantity, never send quantity zero.
- Optional changed values: quantity (positive integer), price (nonnegative,
  at most two decimal places), weight/volume (positive), factor (positive) and
  notBeingBought (snooze). Backend lot rules also apply.
- The app sends factor on proposed single edits; it is not a general multiplier
  on manual/concept edits. Snooze is not deletion; manual single edits reject
  `notBeingBought: true`. Do not infer cross-channel parity.

Replies contain a `type` such as `[Buy Order Concept Line Updated] order line updated`
or `[Proposed Order Line Added] order line added`, with orderLine. Added, Updated,
Removed and Snoozed reflect the resulting line/status. Handled validation/lot
errors produce a Line Error event with `errorMessage`; not all errors are guaranteed
that envelope. **If the resulting line is filtered out there is no reply**, even
after its session change was written. A bounded receive timeout is not proof of
failure: read that editing session to reconcile; never blindly retry.
Order-line **response quantity is a JSON string** such as `"5"` (int64);
send request quantity as a JSON integer, not by copying the response type.

```json
{"type":"BULK_EDIT","token":"<JWT>","data":{"status":"EXISTING","orderLines":[{"supplierProductUuid":"<supplier-product>","quantity":5}]}}
```

Bulk takes 1–200 lines and **one top-level status for all**. Separate batches for
add/update/remove. The bulk-line DTO has no single-edit factor field. Optional
top-level notBeingBought applies to all lines. Success-path replies are objects
with `type` and `status: "OK"` or `"FAILED"`, not per-line results or bare strings;
handled errors can instead be Line Error. Read back the session's lines.

## Save an existing draft

WebSocket edits are session-local, **not saved draft changes**. A fresh session
reads the original draft until this save succeeds:

1. Generate the CONCEPT editing session and edit `/concept/{draftUuid}` as above.
2. Call `BuyOrderConceptServiceV2_update` on that draft with:

```json
{"orderType":"CONCEPT","sessionUuid":"<editing session>","planningTrigger":false}
```

`false` is an example: preserve the current planningTrigger boolean. Explicitly
send the editing session; the server-generated default would lose that linkage.
3. Verify saved quantities/additions/removals using a **separate fresh CONCEPT
session**. An acknowledgement is not a changed-row count.
4. The app's Place also runs this update first. Placement is a separate,
consequential operation: `PurchaseServiceV2_placeOrder` on the saved draft,
with `purchaseSettings.sessionUuid` set to the editing session. Never place to test saving.

## Save edited proposed advice as a new draft

1. Get the intended proposal's `orderMoment.uuid` from
   `ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews`, as the app does.
2. Generate a fresh PROPOSED session with supplierUuid and that orderMomentUuid.
3. Read `ProposedBuyOrderServiceV2_findProposedBuyOrderOverview` with
   **both sessionUuid and orderMomentUuid** query parameters. Without the latter,
   `orderMoment` is null; that does not prove the supplier has no order moment.
4. Edit `/proposed` using that session (and selected orderMomentType where applicable).
5. Call `BuyOrderConceptServiceV2_create`:

```json
{"orderType":"PROPOSED","sessionUuid":"<editing session>","supplierUuid":"<supplier>","orderMomentUuid":"<selected order moment>","factor":1,"planningTrigger":false,"assembly":false}
```

This is the unscaled **purchase** example. Preserve current planningTrigger and
selected factor; do not overwrite an adjustment with 1. factor and containerSimulation
are mutually exclusive. Assembly flows are not covered by this recipe.
The returned new draft contains advice **plus the session's edits**, including
quantity changes, removed lines and added lines. Omitting sessionUuid is valid
only for an **unedited** PROPOSED copy, not for saving session edits.
6. Verify the returned draft with a fresh CONCEPT read session. Placing it, if
separately approved, uses `PurchaseServiceV2_placeOrder` on that draft with
`purchaseSettings.sessionUuid` = editing session. Create/save alone does not place.

## Manual and cleanup

The existing manual workflow remains: fresh MANUAL session → `/manual` ADDED edits
→ `BuyOrderConceptServiceV2_create` with orderType MANUAL and that sessionUuid,
supplierUuid, planningTrigger and assembly=false for a purchase. Save does not imply
session cleanup. This external edition has no session-delete operation (matching its reviewed app
surface). Do not place an order just to clean up. Placement with
purchaseSettings.sessionUuid clears edits; otherwise abandon non-placement
sessions and never reuse them. Never reuse either editing or read sessions
across conversations/runs.

## Read every line when verifying a save

For `BuyOrderConceptServiceV2_findConceptOrderLines`, request
`queryData.page = {"size":25,"from":"0"}` and keep size at most 25.
`from` is the **zero-based page index at the size requested**, not a row offset
and not an index at the number returned. Continue with `"1"`, `"2"`, etc.
Do not stop on a short nonempty page. Stop on an empty page or after collecting
`meta.page.totalElements` unique lines. If the total is not reached, the result is
incomplete: never report lines missing from the order based on a partial read.
Keep session, filters and ordering unchanged; this is not snapshot isolation.

The operator's **2026-11-13** production test of a 66-line draft returned only 28
lines for requested sizes 50 and 201; size 25 returned 25 + 25 + 16. With size 50,
`from="1"` starts at line 51, so blindly advancing after 28 results skips lines.
Atlas has not replayed that test and does not infer a fixed backend cap from it.

The same conservative size-25 traversal guidance is exposed on concept available
products, proposed lines/available products and manual session products/available
products: these six purchase reads pass requested from/size to the same imported
`SeekPagingStrategy` in the pinned backend. Their equivalent production short-page
behavior is **not verified**. Composed-assembly reads are outside this source trace.
If the SDK adds `data._truncated`, follow its `next_page` size/from instead of the
original index; if no continuation exists, treat the read as incomplete. Size 25
is guidance, not a backend validation maximum or a guarantee against SDK trimming.

## Evidence and limits

- Backend: `Optiply/optiply-ms-buy-order-service@e7fed0525711f823891d41a97e35b973b7069789`,
  buy-order-service `endpoints/interfaces/websocket/` handlers and request DTOs,
  `OrderEditorSessionService` and `BuyOrderConceptService.create/update`.
- Frontend production source: `Optiply/optiply-frontend-v2@676d7c07411d2297482e9f021f466e9c064522e8`,
  `src/app/shared/components/orderlines/state/{concept,proposed}-orderlines.state.ts`.
- Bundled Swagger `v2OrderLine.quantity` is string/int64; this is a response field,
  not the integer request DTO.
- Operator-reported production test-webshop checks on **2026-11-14**: each save
  persisted quantity changes, removals and additions; fresh-session reads before
  save saw the unchanged draft; all test drafts were deleted and no orders placed.
  These observations are scoped, not production-wide compatibility certification.
- This update adds contracts/examples/offline regressions, not a WebSocket
  transport, automatic retry, a production mutation, consumer installation or
  permission to run tests against any tenant.
