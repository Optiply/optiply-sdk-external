# Pull-only SDK updates

Owner: Atlas. Audience: SDK maintainers and consuming agents; not customer HelpSite.

## Allowed values: the remaining write fields (2026-12-24, 0.8.0)

Behaviour change for callers: `body_value_problems` (and so `call()`) refuses
these values before sending too. Each limit is the loosest one the web app's
screens allow (frontend `v2`, 2026-12-24), so nothing a user can set in the app
is refused.

- Supplier-product weight and volume (`weight`/`volume`,
  `weightInGrams`/`volumeInCm3`): at least 0. The screens ask 0.01 or more for
  a new value, but the app re-sends a stored 0 when another field of the link
  is edited. Clearing a wrapper with null still works.
- Unchanged on purpose: a number quoted inside a `{"value": ...}` wrapper
  (`{"value": "0"}`) is not range-checked. The web app's supplier-product batch
  update re-sends every stored field that way, and a stored value outside a
  range (a lead time of 0 from an integration) must not block an edit of
  another field. Send numbers unquoted to have them checked.
- Webshop settings: inventory keeping costs (`stockCosts`) 1-99 (%); the sell
  order threshold (`warehouseCapacity`) at least 0; the history length
  (`productCategoryHistoryLength`) 30-365 days; the yearly seasonality
  adjustment 0-1; each A/B/C and X/Y/Z share (`marginCat*`) 0-100 (%).
- New: an object schema can carry `x-optiply-value-rules`, rules a single
  field's bound cannot express, which the checker enforces:
  - `together` + `sum`: the A/B/C shares (and the X/Y/Z shares) are sent all
    three at once and add up to 100, as the classification screens require.
  - `field` + `when`: a range that holds only while a sibling has a given
    value. Creating a promotion follows the create panel: a RELATIVE uplift
    -100 to 1000 (%) and not 0, an ABSOLUTE uplift not 0. The promotion
    editor, the per-product grids and the add-to-promotion dialog save any
    number, so other uplifts get no rule. Without the type sent the rule does
    not apply (the app always sends it).
- Supplier stock fields (`freeStock`, `currentStockOnHand`, `stockPosition`)
  are not edited by any screen and stay unbounded.

## Optiply's allowed values on write fields (2026-12-22, 0.7.0)

Behaviour change for callers: `body_value_problems` (and so `call()`, which
raises `InvalidBody`) now refuses values outside the ranges Optiply's own web
app and Optiply's documented field rules allow, before sending (a supplier lead
time of 0, for one, where the app allows 1-365).

- The checker enforces `maximum`, and swagger 2's `exclusiveMinimum` /
  `exclusiveMaximum` flags, besides `minimum`; a nullable wrapper's `value` is
  held to the bound on its property.
- Write-body fields gained bounds, from the web app's form limits (frontend
  `v2`, 2026-12-21), the services' own validation and Optiply's documented
  field rules. The 365-day cap on supplier-product lead time comes from the service, not from those forms, and the replan
  period's from the order-agenda validator. A table-driven test pins every
  bound on every write body that carries the field. The bounds: lead time (supplier and supplier product), reorder
  period and coverage time 1-365; the order-agenda replan period 1-365; fixed
  costs, EOQ, prices (a purchase price of 0 is allowed), and minimum/maximum
  stock at least 0; MOV 0-999,999.99; the order multiple
  (`purchaseInQuantitiesOf`, and `lotSize`, which sets the same field) and the
  MOQ at least 1; the backorder and lost-sales threshold and reactions 0-9.9
  (multipliers, not switches); service levels in percentage points, 0-99 per
  product and per A/B/C category, 0-99.99 per ABC-XYZ cell; max load and
  container volume above 0 (the app clears them with null, not 0); an
  order-size factor above 0; a container target fill rate above 0 and at most
  1; a line quantity on the bulk line update at least 1 (0 does not remove a
  line there). A buy-order line's
  quantity and price on create must now be above 0, as the spec already said
  (`exclusiveMinimum`) and the service enforces. A number sent as a string
  ("0") is checked as the number.
- Conservative where the product rule is not settled: fixed costs at least 0.
  Promotion uplifts and the service-level simulation inputs are not bounded yet. The ranges apply to every request body the SDK sends, so the container-simulation inputs on the proposed-order line reads are checked too.
- Descriptions say what the numbers mean: the backorder and lost-sales fields
  on supplier create are multipliers from 0 to 9.9, not 0/1 switches, and
  service levels are percentage points (95 means 95%), so a fraction such as
  0.95 is not what is meant.

## MIT license (2026-12-14, 0.6.0)

No behaviour change. The repository is MIT licensed (`LICENSE`, copyright
Optiply B.V.), declared in `pyproject.toml` as `license = "MIT"` with
`license-files` (PEP 639, so the build now needs `hatchling>=1.27`).
optiply-agent vendors none of these files.

## The SDK is a Python library: `optiply-mcp` removed (2026-12-11, 0.6.0)

Breaking for anyone running the local MCP server: the `optiply-mcp` command,
`optiply/mcp_server.py` and the `mcp` dependency are gone. To use Optiply in an
AI assistant, connect the Optiply Agent
(https://help.optiply.com/article/optiply-agent-claude-and-slack): it is the
supported route, with per-account enablement, user permissions and confirmed
changes. Python use is unchanged. The full call signature the MCP tool
`optiply_describe_operation` gave is now `optiply.describe.describe_operation(
client.spec, operation_id)`; approval details stay `client.effect()`. The
reference export no longer carries `x-optiply-mcp-blocker` (the spec's
`mcp_blocker` field stays: `call(dry_run=True)` redacts those bodies).
optiply-agent vendors none of the removed files.

## SDK reference export: `reference/openapi.json` (2026-12-11, 0.5.0)

New file, no behaviour change. `tools/export_reference.py --write` turns the
bundled Swagger 2.0 spec plus the SDK's own operation metadata into an OpenAPI
3.1 reference: every operation with its service, host (`servers`), parameters,
body and response schemas, the sign-in each host accepts, and `x-optiply-*`
extensions for what the client enforces: risk, verification, identifiers,
required body fields, the `queryData.page` contract, headers the SDK sets,
fixed query values, side effects and MCP/transport blockers. Only
`optiply/params.py` gains a definition (`VERIFICATION_LEVELS`, what each
verification value means); no call behaves differently. The help
center (help.optiply.com/developers) renders its SDK reference from a pinned
copy. `tests/test_reference_export.py` fails when the committed file is stale
or disagrees with the client; CLAUDE.md rule 2 now regenerates it first.

## Public repository: customer-facing setup docs (2026-12-11, 0.4.1)

Documentation and package metadata only; no code or API surface change.
README and QUICKSTART lead with the customer path (`pip install
"git+https://github.com/Optiply/optiply-sdk-external"`, `optiply login`,
`optiply-mcp`), link the help-center guide, and state the current 227
operations (they said 150). The version is bumped because pip reinstalls a git
URL only when the version string changes: bump it on every release.

## Customer sign-in: `optiply login` (2026-12-11, 0.4.0)

Authentication change; no API surface change.

- New `optiply` command: `login` (browser, PKCE + loopback 127.0.0.1:8765-8767),
  `login --device` (device code), `status`, `logout`. It signs in through
  login.optiply.com with the Auth0 app "Optiply SDK" (production tenant, public
  native client `MTmFy3eMOHXVqaQkJnqfuMdj2AjPoPTQ`, rotating refresh tokens:
  30 days idle, 90 days at most) for the `/internal` audience.
- `OptiplyClient` picks its identity in this order: explicit bearer token,
  service credentials, then the stored sign-in. Existing configurations keep
  their behaviour.
- The signed-in token also serves app-host operations (the web app sends the
  same user token to both hosts). Service credentials and pasted API tokens are
  still never forwarded to the app host.
- The refresh token and e-mail are stored in the OS credential store via
  `keyring` (new dependency, `keyring>=25`); never in a file (CLAUDE.md rule 4).
- `optiply_session_info` reports `auth` and `signed_in_as`.
- Rotating refresh tokens are shared safely between processes: each refresh
  holds a lock file (`~/.cache/optiply-sdk/refresh-<environment>.lock`, no
  credential in it), starts from the stored token, and a failed refresh clears
  the stored sign-in only if it is still the token that failed. The Auth0 app
  allows a 30-second reuse window as a second safety net.
- On a 401 whose refresh then fails, a signed-in client raises `AuthError`
  ("run `optiply login`") instead of returning the bare 401; a pasted bearer
  token keeps the original 401 as before.
- With no identity at all, construction raises `AuthError` (previously the
  `AuthError` came from the missing `OPTIPLY_CLIENT_ID`), listing every option.
- Production only: the acceptance tenant has no sign-in app.
- Consumers that vendor the source and pass `bearer_token=` (optiply-agent) are
  unaffected: `keyring` is imported only when no other identity is configured.

## Promotion dates in the past are accepted (2026-12-04)

No API surface, authentication or tenant change; the spec's promotion date
descriptions change (`external_surface.json` spec digest updated with it).

The API's description of `startDate`/`endDate` on `PromotionServiceV2_create`,
`PromotionServiceV2_update` and `PromotionServiceV2_updatePromotions` said "must
be greater than today's date", and `body_value_problems` refused a past date
before sending. The backend does not enforce it: live on the test webshop
(2026-12-04), all three stored past dates with HTTP 200 and read back exactly,
and a product linked to a past promotion. The descriptions now say past dates
are accepted and the local refusal is gone, so a promotion that already ran
(for example Black Friday) can be registered.

## Unreachable FE endpoints excluded (2026-11-16, reachability analysis)

A type-checker reachability trace of the production build (FE `7237259e`) found
13 configured resources with no reachable call path; the owner decided to drop
them. 239 -> 227 operations; 38 exclusions; effective target 227 entries / 213
templates. Each reason is in both surface files and `OPERATOR_SCOPE.md`.

| Method | Host | Path | FE resource | Use instead |
|---|---|---|---|---|
| POST | app | `/api/agents/v1/{webshopUuid}/plans/{planId}/steps` | `agents.v1.addStep` | — |
| PATCH | app | `…/plans/{planId}/steps/reorder` | `agents.v1.reorderSteps` | — |
| DELETE | app | `…/plans/{planId}/steps/{stepId}` | `agents.v1.deleteStep` | step update (PATCH, same path) stays |
| GET | API | `/api/dashboard/v1/{webshopUuid}/graph/categories` | `metrics.v1.timeSeries` | — |
| PUT | app | `/api/email/v1/{webshopUuid}/email/template/admin` | `emails.v1.updateDefaultTemplate` | — |
| PATCH | app | `…/sources/{flowID}/{webshopID}/linkedSources` | `integrations.v1.updateLinkedSource` | read and create on the same path stay |
| GET | app | `/api/legacy/webshops/{id}/dashboardcache` | `webshopLegacy.v1.dashboardCache` | — |
| POST | API | `/api/supply/v1/supplier/products` | `supplyGRPC.v1.updateMultiple` | `SupplierProductService_batchUpdateSupplierProducts` |
| POST | API | `/api/supply/v2/{webshopUuid}/supplier-products/create` | `supplyGRPC.v2.batchCreateSupplierProducts` | `SupplierProductService_create`, one per link, as the app does |
| POST | app | `/api/waymatch/v1/{webshopUuid}/api/v1/match` | `invoiceMatching.v1.match` | `Frontend_invoiceMatching_v1_matchAsync_post` |
| POST | app | `/api/waymatch/v1/{webshopUuid}/api/v1/parse-invoice` | `invoiceMatching.v1.parseInvoice` | the parse-file / parse-header calls |
| POST | API | `/api/webshop/v1/{webshopUuid}/accounts` | `webshopGRPC.v1.associate`, `accountWebshop.v1.findAll` | — |

Search ranking: `Spec.search` now weighs each term by its squared
rarity. With plain rarity, "link predecessor" ranked the predecessor writes
within 0.01 of the linked-source operations, and this removal flipped the order.

## Legacy v1 email templates excluded (2026-11-16, later the same day)

Owner decision: an endpoint wired only in FE code that nothing imports is not
sent by the build. The build's v1 email-templates service is imported by no
module but its own spec (templates moved to `emails.v1`), so its three entries
became scope exclusions and their operations left the SDK:

| Method | Host | Path | FE resource |
|---|---|---|---|
| GET | app | `/api/legacy/webshops/{webshopUUID}/emailtemplates` | `webshopLegacy.v1.fetchEmailTemplates` |
| POST | app | `/api/legacy/webshops/{webshopUUID}/emailtemplates` | `webshopLegacy.v1.saveEmailTemplates` |
| PATCH | app | `/api/legacy/webshops/{webshopUUID}/emailtemplates/{emailTemplateId}` | `webshopLegacy.v1.updateEmailTemplates` |

Counts: 265 entries (247 templates) in source accounting; 25 exclusions; the
effective target is 240 entries / 223 templates; 239 operations (242 before).
All three were app-host operations, which API-credential consumers could not
call. Use the `emails.v1` template operations instead.

## FE-exact surface, re-pinned to the production build (2026-11-16)

Owner decision: the external SDK now exposes exactly the HTTP method + URL pairs
the web app's current production build sends. Both surface files are re-pinned
from FE `a8ed3114` (2026-09-17) to the production build `7237259e`
(`v2-last-deploy`, deployed 2026-11-11); the acceptance catalog is read from
the same revision so both keep one resource set. This supersedes the 2026-09-18
rule that missing call sites are not exclusion evidence, and the owner-confirmed
continuity for HubSpot identification, the app-host webshop lookups and the
delivery-issues read. `OPERATOR_SCOPE.md` has the rule, evidence and full
exclusion list.

Counts: 265 configuration entries (247 templates) stay in source accounting; 22
are explicit exclusions; the effective target is 243 entries / 225 templates;
242 operations (244 before).

**Removed: 18 operations the production build never sends.** Their entries are
now scope exclusions; calling the resource raises before sending.

| Method | Host | Path | FE resource |
|---|---|---|---|
| GET | API | `/api/buy-order/v2/{webshopUuid}/delivery/issues` | `deliveriesGRPC.v2.findAllIssues` |
| GET | API | `/api/buy-order/v2/{webshopUuid}/proposed/issues` | `proposedBuyOrdersGRPC.v2.findAllIssues` |
| POST | API | `/api/account/v2/hubspot/identification-token` | `account.v2.getHubspotIdToken` |
| GET | API | `/api/account/v2/intercom/identity/{accountUuid}` | `account.v2.fetchIntercomData` |
| POST | API | `/api/account/v2/{accountUuid}/intercom/messenger/token` | `account.v2.generateIntercomToken` |
| POST | API | `/api/supply/v1/{webshopUuid}/supplier` | `supplyGRPC.v1.createSupplier` |
| GET | API | `/api/supply/v1/{webshopUUID}/suppliers/name` | `supplyGRPC.v1.fetchSuppliers` |
| GET | API | `/api/supply/v1/supplier/products/links` | `supplyGRPC.v1.links` |
| GET | API | `/api/supply/v1/{webshopUuid}/supplier/{supplierUuid}/webshop-products/disconnected` | `supplyGRPC.v1.disconnectedWebshopProducts` |
| POST | API | `/api/product-import/v1/{webshopUuid}/import/{uuid}/errors` | `productImport.v1.fetchErrorLines` |
| POST | API | `/api/supply-import/v1/{webshopUuid}/import/{uuid}/errors` | `supplyImport.v1.fetchErrorLines` |
| GET | app | `/api/webshop/v1/webshops` | `webshop.v1.fetchAll` |
| GET | app | `/api/webshop/v1/webshop/{id}` | `webshop.v1.fetchOne` |
| GET | app | `/api/legacy/webshops/{id}/servicelevelparameters` | `webshopLegacy.v1.parameters` |
| GET | app | `/api/legacy/webshops/{webshopUUID}/integrations/integrationjobs` | (left the FE configuration) |
| GET | app | `…/integrations/existingintegrations` | (left the FE configuration) |
| GET | app | `…/integrations/supportedsources` | (left the FE configuration) |
| POST | app | `…/integrations/create/{coupling}` | (left the FE configuration) |

The API-host webshop list (`GET https://api.optiply.com/api/webshop/v1/webshops`)
stays: the FE uses it. Use it instead of the removed app-host list. The supplier
v2 create stays. No path now needs the `x-optiply-origins` same-path/different-host
extension; the loader still supports it.

**Added: 16 operations the production build sends,** all on the app host, all
with the FE's headers (`X-User-UUID`, `X-Webshop-UUID`) except the HotGlue read:

| Method | Path | Risk |
|---|---|---|
| GET | `/api/agents/v1/{webshopUuid}/insights` (`status`, `lang`, `limit`) | read |
| GET | `…/insights/handled` (`since`, `limit`, `lang`) | read |
| GET | `…/insights/mutes` | read |
| DELETE | `…/insights/mutes/{muteId}` | destructive |
| GET | `…/insights/{insightId}` | read |
| POST | `…/insights/{insightId}/act` (`{action, subject_uuid}`) | write |
| POST | `…/insights/{insightId}/complete`, `/dismiss`, `/restore` | write |
| POST | `…/insights/{insightId}/mute` (`{scope, kind, supplier_uuid, entity_uuids, reason}`) | write |
| GET | `…/insights/{insightId}/sub_cards/{subjectUuid}/rows` (`offset`, `limit`, `lang`) | read |
| POST | `…/insights/{insightId}/sub_cards/{subjectUuid}/complete`, `/dismiss`, `/restore` | write |
| DELETE | `/api/agents/v1/{webshopUuid}/feedback/{runId}` | destructive |
| GET | `/api/hotglue/v1/hotglue/{webshopUuid}/jobs/{flowId}/{tenant}/status` (`job_root` required) | read |

The insight and feedback routes are served by optiply-agent; their parameters
were checked against its routers. The two snooze routes are configured but the
build does not call them, so they are exclusions.

Consumers that called a removed operation must switch to the FE's route (the
API-host webshop list, the supplier v2 create) or stop: there is no fallback.
Rollback: the previous complete revision `d0f622b1b0d038045a0d1b062bf9723ec1cf6ce2`.
Offline tests only; no live call was made for this change.

## Retired import service excluded (2026-11-16)

The import service (`/api/import/v1`) is retired: imports now run through HotGlue,
and the service is no longer running, so every call returns 503 after about 10 s
(observed 2026-11-14 on its import list and single-import reads). The backend lead
confirmed this on 2026-11-16. Its five FE configuration entries are now explicit
scope exclusions, like legacy authentication, and their operations are removed:

| FE resource | Removed operation |
|---|---|
| `importsGRPC.v1.findAll` | `POST /api/import/v1/{webshopUuid}/imports` |
| `importsGRPC.v1.findOne` | `GET /api/import/v1/{webshopUuid}/import/{uuid}` |
| `importsGRPC.v1.retry` | `POST /api/import/v1/{webshopUuid}/import/{uuid}/retry` |
| `imports.v1.upload` | app-host `POST …/import/use-csv/webshop-product` |
| `imports.v1.uploadSuppliers` | app-host `POST …/import/use-csv/supplier` |

The SDK now exposes 244 operations for a 245-resource / 227-template target; all
251 raw entries stay in source accounting. `call_resource` on an excluded resource
raises. Check an import's progress through the HotGlue job reads instead. The
separate product-import and supply-import error-line reads
(`/api/product-import/v1`, `/api/supply-import/v1`) are unchanged.

## Order-line editor channels and saving (2026-11-15)

See [ORDER_LINE_EDITING.md](ORDER_LINE_EDITING.md) for manual, existing-draft
and proposed editing. Existing describe-operation/effect wire semantics now carry
all three WebSocket channels, authenticated edit/bulk messages, filtered/no-reply
behavior, 1–200-line bulk acknowledgements and string response quantities.
CONCEPT edits save through update; PROPOSED edits save through create with the
editing sessionUuid. The no-session PROPOSED copy is only an unedited copy.
Every edit flow needs a fresh dedicated session, never the shared read session.
Proposed overview needs orderMomentUuid; select it from the proposal-overviews list.

Source-reviewed against pinned backend/frontend revisions; November 14 runtime
checks are explicitly operator-reported, not replayed. No transport, API surface,
authentication, risk policy or production mutation changes. Consume the complete
manifest-verified SDK revision; downstream installation is not implied.

## Safe line-read paging follow-up (2026-11-15)

`findConceptOrderLines` now carries a paging note next to its session recipe:
size at most 25, zero-based `from` at that requested size, empty-page/totalElements
termination, and no early stop on a short nonempty page. The 66-line observation
retains the operator's November 13 date. The same conservative traversal recipe
is exposed for the six source-traced purchase-editor line/product reads, without
claiming the sibling reads have a verified 28–30-line server cap. SDK truncation
continuation is separate. No automatic transport or paging behavior changed.

## Contract

Read `UPDATE_MANIFEST.json` at an immutable Git commit in this SDK repository.
Never mix files from different SDK revisions or editions. The manifest declares
its audience, SDK version, full source-file SHA-256 inventory, API spec hash,
operation-contract hashes, rollback revision and compatibility boundary. The
containing Git commit identifies the release; it is intentionally not embedded
in its own hashed files. Hashes verify integrity, not publisher identity: obtain
the commit from this authorized repository, not an untrusted message.

No callback, acknowledgement or smoke/replay report to Atlas is required.
You may skip releases and obtain a complete checkout; deltas are optional.
Availability does not mean every consuming agent has installed an update.

## Install from a complete source revision

1. Fetch this repository using your existing authorized read access and check out
   the exact reviewed commit into a fresh directory (not over an existing SDK).
2. Run `python tools/sdk_update.py --check` before installation. A mismatch fails
   closed: do not mix, repair or silently accept individual files.
3. Create a separate virtual environment and run `python -m pip install .` there.
   Do not install multiple editions into the same environment: they share the
   `optiply` namespace and command name.
4. The wheel includes its API spec. Explicit `OPTIPLY_SPEC_PATH` or `spec_path`
   remains available for the matching revision; the external edition rejects a
   replacement spec that differs from its reviewed surface.
5. Keep the previous environment and commit for rollback. Switching your own
   deployment remains your responsibility and does not require reporting to Atlas.

No new authentication flow is introduced. Existing authentication, tenant binding,
risk disclosure and caller approval responsibilities remain unchanged. Do not
place credentials in Git, manifests, archive contents or support messages.

## Optional full archive and delta

`python tools/sdk_update.py --check --archive ../sdk-snapshot.zip` creates a
complete deterministic source snapshot and prints its SHA-256. It never contacts
an API. Keep the ZIP outside the source tree. You can verify a clean extracted
snapshot with the same helper. For an optional difference, add
`--previous /path/to/previous/UPDATE_MANIFEST.json`; a full checkout remains the
authoritative update, and schemas/helper changes need review even when operation
IDs are unchanged.

## Version 0.1.1 — historical merged packaging baseline

Adds bundled-spec loading, deterministic full-source manifests and offline update
checks. The external edition pins its existing spec to prevent accidental loading
of a different API surface. No API route, request/response schema, authentication
flag or source/live verification date is promoted by this packaging change.
The manifest retains the original SDK source revision and says when deployed API
compatibility has not been established. This historical source version was merged;
that does not imply package-registry publication, consumer installation or a new
claim that every API operation was retested against production.

## Acceptance-report follow-up (2026-09-17)

Adds scoped contract guidance and offline regressions; specs and API surface stay
unchanged. Transport failures for mutations now carry an explicit unknown-outcome
warning and structured `retry_safe: false` in the existing error body. No retry,
authentication, approval or tenant policy is relaxed. See ACCEPTANCE_CONTRACTS.md.
This guidance is merged in repository source. It is not deployed-compatibility,
package-registry release or consumer-installation approval.

## Historical 0.2.0 candidate — production configuration ceiling

Breaking change: removed four promotion/supplier export operations whose paths
are configured only on the legacy application host, not the SDK API host. This
candidate exposes 150 operations; it does not redirect credentials or requests to
a different host. Existing retained request/response contracts are unchanged.
Consumers using those export operations must stay on their previous environment
until a reviewed replacement exists; there is no automatic fallback. The manifest
records the previous candidate revision for rollback. Rollback also restores the
old, nonconforming surface and is not approval to keep distributing it.

Only URLs in the pinned FE production configuration may enter this external SDK.
`optiply/production_surface.json` holds the relevant sanitized references, and
loading the spec checks that ceiling. URL presence does not establish HTTP verbs,
parameter meaning, authentication compatibility or complete schemas. New entries
require those checks; missing source reads never authorize removals. Atlas stages
a prepared daily source comparison and add/remove candidate stage under the existing PR-only
policy. This is a review candidate, not an automatic merge or release.

## Version 0.3.0 — owner-directed production scope

This source update is delivered through an explicitly reviewed merge, not an
automatic release or proof of deployed availability. Install only its immutable
merged revision and validate the complete manifest. No package-registry publication
or consumer rollout is implied. The complete raw FE catalog is retained: 251 resources / 233 distinct
origin-path templates. The owner explicitly excluded only legacy authentication
`auth.v2.token`; the effective target is 250 resources / 232 templates. It now
contains 249 operations. Scope exclusions are reported separately, never erased
from source accounting. See `OPERATOR_SCOPE.md` for evidence and exact decisions.

HubSpot identification and the app-host webshop GETs use the recorded request
contracts plus owner-confirmed continuity, not a newly observed live call.
Webshop single lookup requires the numeric id explicitly, never the bound UUID.
API and app collection GETs coexist through `x-optiply-origins`; the loader,
manifest, coverage and fingerprint checks preserve both instead of shadowing one.
The delivery-issues read (`GET /api/buy-order/v2/{webshopUuid}/delivery/issues`) is
callable per owner direction; the historical 501/UNIMPLEMENTED audit is preserved
as advisory, not a dispatch prohibition. (Superseded 2026-11-16: FE-exact.)
Legacy password authentication is absent from operation discovery and dispatch.
Existing normal authentication support remains; no password-in-URL flow is added.

App calls require explicit `app_bearer_token`; API credentials are not silently
forwarded. Declared X-User-UUID headers require `user_uuid`; webshop headers follow
the actual route. Verified UUID binding is strict by default. Unmapped numeric-ID
ownership is not inferred. Config/identity-token operations remain library-only
where generic MCP output could expose credential material; safe application code
can consume native data. API destinations are production-only and credential-bearing
redirects are refused. Write-approval and unknown-write/no-blind-retry behavior remain.

Multipart uploads use explicit file bytes, not implicit filesystem reads. HotGlue
uses `files={"data": ("example.csv", csv_bytes, "text/csv")}`. MCP upload objects
use field/filename/content_base64/content_type; previews hide bytes. Invoice PDF
and JSON can coexist; the ingested-invoice branch is exclusive. SSE uses stream(),
not buffered call(); binary .data stays bytes and non-sensitive to_dict() encodes
base64. API resource aliases require an explicit method.

Validate with the clean installed SDK and independently acquired source catalog:

```text
python tools/check_production_parity.py --expected-catalog /outside-sdk/full-production-catalog.json --expected-contracts /outside-sdk/source-reviewed-contracts.json --report /outside-sdk/parity.json
```

The checker accounts for the exact approved exclusion and both origin-specific GETs.
Zero URL gaps is not standalone request-contract review, live compatibility or
publication approval. Do not manufacture an expected baseline from an unreviewed
candidate. Keep complete rollback revision
`e3b22087365a8e0e839939a96d3bf5eefab41e5e`; never mix individual SDK files.

## Version 0.3.1 — merged production and acceptance routing

Fixes the 0.3.0 restriction that rejected legitimate alternate Optiply Auth0
tenants during `Credentials` construction. The default remains unchanged.
`Credentials(token_url=...)` and `OPTIPLY_TOKEN_URL` accept only:

- `https://login.optiply.com/oauth/token` (default production custom domain)
- `https://optiply.eu.auth0.com/oauth/token` (production Auth0 domain)
- `https://optiply-staging.eu.auth0.com/oauth/token` (acceptance Auth0 tenant)

Use the client ID/secret registered in the selected tenant; the default audience
remains `https://api.optiply.com/internal`. No automatic tenant fallback, wildcard
domain matching or configurable trust-list bypass is added. Exact HTTPS endpoints
are checked at construction and before credential transport. Redirects remain
disabled and transport/response error details remain suppressed.

The merged source also removes the production-only API restriction. Select
`base_url="https://api.optiply.com"` (default) or
`base_url="https://api-accept.optiply.com"`; `OPTIPLY_BASE_URL` is equivalent.
The selected environment maps every operation through the paired FE catalogs,
including acceptance app routes on `https://dashboard.acceptance.optiply.com`.
Both files at FE `a8ed3114e91a88158cf67a651afa4a28607af823` contain 251 resource
keys: 168 API and 83 app entries. All API paths match; 73 app paths differ, so
changing only the app hostname is insufficient. The bundled `acceptance_surface.json`
retains exact configured paths alongside the existing production catalog.

The 249 reviewed operations and their canonical IDs/request contracts stay the
same. Configuration paths change by environment; no URL-only configuration
invents a new method or schema. `effect()` and dry-run show the selected route;
raw spec discovery retains canonical production contract identities.

Use the matching tenant credentials and set `token_url` / `OPTIPLY_TOKEN_URL`
explicitly for acceptance M2M. The SDK rejects a known M2M endpoint/environment
mismatch before transport and requires a new client to switch environments. It
does not silently select a tenant for existing secrets. Caller-supplied API/app
bearer tokens must belong to the selected environment; the SDK does not verify
JWT signatures or infer token permissions. App operations still require explicit
`app_bearer_token` and never fall back to API credentials. Arbitrary destinations,
HTTP and redirects remain blocked; tenant/write/unknown-outcome controls remain.

Offline tests use synthetic credentials and mocked responses. They prove routing
and guard behavior, not live grant success, backend deployment/schema parity or
scheduled-job recovery.

PR #3 merged this routing change at
`b7dbfd4a015b28754305822e396587f9b959dc77`; current `main` contains it. Consume an
immutable current-main revision and check the full snapshot manifest. This proves
source delivery, not package-registry publication, consumer installation or live
authentication. Keep complete rollback revision
`93313f84fda3e1dfcbe931c3fe81cda94757ad41` (which retains the original
token-endpoint limitation).

## Proposed-order draft contract follow-up (2026-09-24)

Adds the agent task "Save a proposed order as a draft," the exact frontend-shaped
`BuyOrderConceptServiceV2_create` body, the separate `orderType` and
`orderMoment.type` enums, and overview-count reconciliation. It records scoped
acceptance evidence: `PROPOSED` copied 27 of 27 products, while a missing/invalid
create `orderType` silently made an empty draft. No API surface, authentication,
tenant policy or production claim changes.

## Trace-review contract follow-up (2026-09-25)

Adds operation-specific `BODY_CONTRACTS` and corrected Swagger annotations for
compact overview date filters, concept sessions/WebSocket edits, concept updates,
promotions, delivery receipts/completion, placed-order lines/paging, simulators
and supplier replenishment-period writes. Offline regressions verify the corrected
requiredness, bounds and aliases. The source update is not package publication,
consumer installation, mutation authorization or production-wide certification.

## QA follow-up: MCP errors, list truncation, backend details (2026-09-28)

Three QA-reported defects, no API surface, authentication or tenant change:

- MCP tools now fail as tool errors (`isError=true`) instead of returning an
  error dict that MCP reported as success. The JSON error payload is unchanged
  and is the error's text content, including the unknown-write-outcome
  disclosure (`retry_safe: false`).
- An over-limit list response keeps as many items as fit `max_response_chars`
  instead of a fixed 25; `truncate_list_to` now defaults to `None` and only
  caps the count when set. The MCP server takes `--max-response-chars` /
  `OPTIPLY_MAX_RESPONSE_CHARS`. The `_truncated` marker still reports the
  original total.
- `OptiplyError` adds `public_message`/`public_body`: a backend message that
  exposes internals (class names, SQL, stack frames) is withheld there, and
  server-error bodies and internal service names are dropped. The MCP server
  returns only these and logs the raw error. `str(exc)` and `body` are
  unchanged, so library consumers that classify or log raw errors keep working.

## Manual-agenda replan precondition (2026-09-28)

`OrderMomentService_userManualReplanAgenda` must not be called when the supplier
field `agendaManagedManually` is true (`supplier.agenda_managed_manually` in the
buy-order database). The current backend rejects that case before order-moment
or replan-audit writes. Its HTTP 500 message means nothing was done; treat it as
a business precondition, not a server fault to retry. Raw 5xx text is diagnostic
only and is not customer-safe.

## QA follow-up: paging, deprecated promotion fields, body values (2026-09-29)

No API surface, authentication or tenant change; the spec gains annotations only
(`external_surface.json` spec digest updated with it).

- A trimmed `queryData.page` response is aligned to a smaller page: `meta.page.size`
  and `meta.page.current` are rewritten to the rows actually returned, and
  `_truncated.next_page` is the exact page to request next. Requesting the next
  page at the original size used to skip every row that did not fit.
- The flat `increase`/`upliftType` on `PromotionServiceV2_update` and
  `_updatePromotions` are marked `deprecated` (live: 400/500 "deprecated"); the
  nested `uplift: {increase: {value}, type}` is the working shape.
- New `client.body_value_problems` and `InvalidBody`: deprecated fields, enum
  values (nested too), `minimum` (MOV and lead time now `minimum: 0`), and dates
  whose description says they must be after today are refused before sending.
  The API accepted all of these with a 200 (QA: MOV -5, lead time -3, promotions
  dated 2020, `orderType: "BOGUS"` creating an empty draft). Today itself is
  accepted. MCP reports these as `invalid_body` tool errors.

## Live-sweep follow-up: object where a plain value is expected (2026-09-29)

`body_value_problems` also refuses an object or list sent to a field the spec types
as a plain integer, number, boolean or string. Found by the optiply-agent live
contract sweep: `PromotionServiceV2_create`'s `uplift.increase` is a plain int32
(unlike the `{"value": N}` wrapper on update), and a wrapper there answers an opaque
400 proto error. No spec or surface change.

## Search sees request field names and splits camelCase (2026-10-18)

`Spec.search` also matches the names of an operation's query parameters and
request-body fields (nested objects as dotted paths; nullable wrappers are leaves),
and splits camelCase in the query. Found by the optiply-agent trace audit
(2026-10-10..17): a product's predecessor exists only as `predecessorUuid` /
`combinePredecessorStock` on `WebshopProductService_update`, which has no summary,
so a search for "predecessor" missed it and the agent told a customer product
replacement does not exist. A term scores 3 in the operation id and 1 anywhere
else, as before; a multi-word token found whole in the id or as a field name scores
2 more. Results found through fields carry `matched_fields` in `brief()`.
`Operation.matched_fields` is excluded from equality. No spec, surface, risk or
transport change.

## Search follow-up: term rarity (2026-10-21)

On top of field-name search, each term now weighs by its rarity across operations
(operation id 2, field name 1.5, elsewhere 1), and a trailing "s" is dropped.
"link predecessor", the query the agent ran for Proforto on 2026-10-16, ranked
every `*LinkedSource` operation above the predecessor writes because "link"
names 12 operations; `WebshopProductService_update` and `_multipleUpdate` now rank
2nd and 3rd. No spec or surface change.

## Order-editor sessions: always generate, never hardcode (2026-11-13)

Every operation that takes a `sessionUuid` (path, query, body or
`purchaseSettings.sessionUuid`; 22 in this edition) now carries
`order_editor_session` in its `wire_semantics`/body contract: where the value goes,
which `OrderEditorSessionServiceV2_generateSession` context to open
(MANUAL: `supplierUuid`; CONCEPT: `supplierUuid` + `buyOrderConceptUuid`;
PROPOSED: `supplierUuid`) and the rule: one generated session per order flow, never
hardcoded, invented or reused. `generateSession` carries the full lifecycle as
`params.ORDER_EDITOR_SESSION_CONTRACT`; the operation list is
`params.SESSION_BOUND_OPERATIONS`, and a test fails when the spec gains a
`sessionUuid` that is not listed.

Verified live on 2026-11-13 against the production API on the test webshop with
both editions: generation works for all three contexts and a generated session
works on every session-bound read. The API does not validate the value: a random or
all-zero UUID also answers 200 and reads as a session with no edits. Sessions do
hold state: a line added over the manual WebSocket to session A showed in A
(3 units) and not in a fresh session B, and passing A again returned it again,
so a reused value carries one flow's edits into another flow's reads and drafts.
This edition has no session delete operation (the app never deletes either);
placing an order with `purchaseSettings.sessionUuid` clears the session's edits.
The all-zero live-read verdict now says a 200 is not proof of a valid session.
No spec, surface, risk or transport change.

## Order-editor sessions: reads vs edits scope (2026-11-13)

Follow-up to the entry above. Live the same day: one session generated for a MANUAL
context on supplier C returned results byte-identical to each order's own fresh
session for proposed lines and overview (two other suppliers), draft lines and
overview, and the manual overview of another supplier. The session context does not
scope reads. `ORDER_EDITOR_SESSION_CONTRACT["scope"]` now says one session may serve
every read in a user session or conversation, while a manual draft or placement still
needs a fresh session dedicated to that order (the session keeps WebSocket line edits
and a later create copies them). The `never` rule names those two cases. No spec,
surface, risk or transport change.

## Maintainer validation

Run `python -m unittest discover -s tests`, then `python tools/sdk_update.py --write`
and `python tools/sdk_update.py --check`. Manifest generation is candidate creation,
not review approval. Build/install the wheel separately and inspect its contents.
Do not use the live-client smoke script in unattended production validation.
A failed boundary or source check leaves the last reviewed SDK in use.
