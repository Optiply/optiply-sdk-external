# SDK (external) development history

The dated provenance and investigation log moved out of `CLAUDE.md` on 2026-11-15: the
internal/external split and its audits, early verification and authentication notes, the
2026-09-10 acceptance confirmation, the 2026-09-11 false alarm, and the open-items list as it
stood. It is a record, not current guidance; counts and decisions describe the revision they were
written for (the current scope rule and working rules are in `CLAUDE.md`). Add new investigation
write-ups here, newest last.

## Historical provenance

Derived from the internal Optiply SDK (245 operations) by cross-referencing
every operation against the Optiply web application's own frontend source —
not by guessing from operation names. An operation is included here only if
it has a confirmed call site in the application. 154 of 245 operations
matched; the rest were excluded.

**Resolved 2026-09-11, definitively — all 91 excluded operations confirmed
genuinely unused.** The original split (above) was built from a
static-analysis CSV of frontend call sites with known gaps — source
citation, not exhaustive tracing. Re-audited directly against a live clone
of `optiply-frontend-v2` instead. The frontend's entire HTTP layer funnels
through exactly one mechanism: `ConfigStoreService.getEndpointForResource()`
looks up every callable URL in `src/assets/configuration-{env}.json`, and
only `src/app/core/api/**/*.service.ts` files ever call it — confirmed via
`grep -rl HttpClient src/app` matching nothing else. Because that config
file is the frontend's *complete* catalog of every URL it can possibly call,
and the `core/api` services are the complete catalog of which config entries
are actually wired to an HTTP verb, the two together make this an exhaustive
check, not a sample: extracted all 168 config entries targeting
`api.optiply.com`, normalized paths, and diffed against all 245 operations.
**Zero of the 91 excluded operations have a real, wired-up frontend call
site.** (20 of the 91 had a coincidental path-shape match that needed manual
disambiguation — dead config keys never referenced by a `.service.ts` file,
verb mismatches, or collisions with the legacy `app.optiply.com` monolith,
which shares path shapes with the gRPC-gateway API by coincidence. All 20
resolved to false positives on inspection.)


**Separate finding, not a split issue**: the frontend's `exportsGRPC` config
(`GET /api/exports/v1/{webshopUUID}/exports`, `PATCH
/api/exports/v1/{webshopUUID}/export/{fileUUID}/rename`, both genuinely
called from `exports.service.ts`) targets `api.optiply.com` but matches
**no operation in the swagger at all — not even in the internal SDK's 245**.
This is a swagger/spec completeness gap upstream of the internal/external
split, not something to fix here. See the internal SDK's `CLAUDE.md`.

**Production-configuration ceiling, reviewed 2026-09-17:** the current candidate
contains 150 operations. Four export routes were removed because production
configuration lists them only on the legacy `app.optiply.com` host, not on this
SDK's `api.optiply.com` host. A coincident path does not establish the same endpoint.
The 154-operation counts elsewhere in this historical audit describe the earlier
revision. See `UPDATING.md` for the breaking-removal boundary.

`optiply/production_surface.json` contains only the configuration references needed
by the retained SDK, pinned to the FE revision. The loader and offline tests check
host plus path-template coverage. Configuration contains no HTTP methods or request
schemas: URL presence alone never approves additional verbs or contracts. The
prepared Atlas comparison uses a fresh independent source read, not this shipped
subset as its source of truth. Review branches remain distinct from releases.

**When in doubt about re-including something in the future, verify against
the application's actual behavior** — this file's exclusion list is now a
verified audit, not a starting point, but the frontend will keep changing.

## What's genuinely verified vs. carried over

Wire-format contracts, risk classifications and pagination behavior in
`params.py` are carried over from the internal SDK's live testing — the
underlying API behavior doesn't change based on which SDK calls it. What's
*not* re-verified: whether every included operation behaves identically when
called with the end user's own token or a distinct external-scoped service
credential (see "Authentication" in README) rather than the identity used
during internal testing. Re-run the smoke test and a sample of writes against
whichever identity this actually ships with before treating it as
production-ready.

## Authentication: bring-your-own-token, added 2026-09-10

`OptiplyClient(bearer_token=...)` / `OPTIPLY_BEARER_TOKEN` / `set_bearer_token()`
— use the calling agent's already-available end-user JWT directly instead of
a shared service credential. See README's "Authentication" section for the
full reasoning (it's a materially stronger tenant boundary than
client_credentials) and `optiply/auth.py`'s `BearerToken` class for the
implementation. This is very likely the mode this SDK should actually ship
with, given the consuming agent already receives that token per request —
treat the client_credentials/dedicated-Auth0-client path below as the
fallback for contexts with no per-user token (e.g. a background job), not the
primary plan.

## Structural notes

- `api_swagger.json` here is a **filtered** export — paths, `definitions` and
  the `tags` list pruned to only what the 150 retained operations reference.
  It is not simply the internal SDK's spec with entries hidden; the internal
  operations' definitions do not exist in this file at all. (An earlier pass
  missed pruning `tags` and leaked every internal service name even though
  their operations were absent — worth remembering if this file gets
  regenerated by hand rather than through the same filtering script.)
- `optiply/params.py` was rewritten for this repo, not copied verbatim — it
  carries only the identifier map, risk overrides, and body contracts
  relevant to the 150 retained operations, with internal-only investigation
  narrative stripped in favor of the underlying technical facts (wire
  formats, required fields, safety gaps).
- `optiply/read_audit.py` is generated (filtered from the internal SDK's
  source-reviewed audit) — do not hand-edit.
- `optiply/client.py`, `spec.py`, `auth.py` are copied from the internal SDK
  unmodified — this plumbing is generic and doesn't hardcode an operation
  list.

## Confirmed 2026-09-10: acceptance environment + a real bug fix

Tested bring-your-own-token against `api-accept.optiply.com` with a token
issued by logging into acceptance, alongside the production case already
documented above. Result: **environment separation is by token issuer (the
Auth0 tenant that signed it), not by the `aud` claim** — the acceptance token
carried the identical audience string as a production token
(`https://api.optiply.com/internal`) and was still correctly scoped by the
gateway to only the matching environment. See README's "Acceptance vs.
production" section for the full request/response evidence.

This surfaced a real, now-fixed bug: `OptiplyClient.call()`'s one-retry-on-401
logic invalidated the `BearerToken` and immediately retried, which for a
`BearerToken` (unlike `TokenManager`) raises `AuthError` from inside the
retry's `_send()` before a second request is even sent — discarding the
original response and replacing every first-401 reason with a generic
"likely expired or revoked" message. A cross-environment token, a revoked
token, and an actually-expired token were all indistinguishable. Fixed by
catching that specific `AuthError` on the retry and falling through to the
original response, so the real gateway message (`Authentication failed`,
`Jwt issuer is not configured`, etc.) reaches the normal `OptiplyError` path
with `status`/`body` intact. `AuthError`/`auth_expired` is now reserved for
actually reusing a token this SDK already had rejected, without calling
`set_bearer_token()` first — a materially different situation than a fresh
token's first 401.

## False-alarm investigated 2026-09-11: BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews

A downstream agent using this SDK reported a live 404, pointing at this
operation's `read-supported` (not `live-confirmed`) status as if it
explained a known-flaky endpoint. Investigated and found the opposite:
re-tested live (clean 200), and checked production gateway logs directly —
dozens of real calls across many distinct real webshops over 7 days, all
200, zero 404s anywhere. `read-supported` means "not yet proven against
arbitrary inputs," not "known unreliable" — that distinction wasn't clear
enough and caused a downstream team to write off their own bug as an SDK
limitation. The far more likely cause of a 404 here is the calling
identity lacking access to the specific `webshopUuid` used, matching this
backend's established pattern of masking authorization failures as 404
rather than 403. If this
recurs: get the exact `webshopUuid` and `base_url` the caller used — that's
directly checkable against gateway logs.

**Update, same day: got the caller's actual `base_url`, and it was neither
guess.** The downstream agent had constructed the client with
`base_url="https://api-accept.optiply.com/internal"` — the OAuth *audience*
string, not the API host, with `/internal` copied straight over because it
looks exactly like a host+path. Confirmed with the caller's own token: the
identical request against `.../internal/api/buy-order/v2/{uuid}/concept/overviews`
returns a 404 with an empty body (`server: istio-envoy` — a gateway routing
miss); the same request against `.../api/buy-order/v2/{uuid}/concept/overviews`
(no `/internal`) returns a clean `200 {"orders": [...], "meta": {...}}`. So
this specific report was neither an authorization gap nor an endpoint flake —
every call this agent ever made 404'd, including its `WebshopService_findAll`
sanity check, which also silently failed the same way. `OptiplyClient.__init__`
now raises immediately if `base_url` ends with `/internal`, so this fails loud
at construction instead of as an unexplained 404 on every call. The general
diagnostic advice above (check `webshopUuid` access) still stands for cases
where `base_url` checks out.

## Open items

1. ~~Resolve the ~44 ambiguous exclusions against actual product knowledge~~
   — **DONE 2026-09-11**, definitively: audited directly against the real
   frontend source instead of the original static-analysis CSV. All 91
   excluded operations confirmed to have zero real call sites. See the
   provenance section above.
2. ~~Confirm bring-your-own-token works with a real end-user JWT~~ — **DONE**,
   confirmed with a real production login token: webshop discovery, POST-list
   reads, and tenant binding all worked identically to client_credentials
   mode. **But this surfaced an important correction**: the tenant-narrowing
   benefit claimed in README's "Authentication" section does not hold the way
   described for every user. The token tested belonged to an Optiply
   employee, whose own login saw 315 webshops — barely fewer than a shared
   service credential's 324. The "only reaches webshops that real user
   belongs to" reasoning holds for an *ordinary customer's* own token; an
   Optiply staff member's identity apparently carries broad cross-customer
   visibility too, through employee-level access rather than an API-client
   grant. Whether this SDK actually receives an ordinary customer's token or
   an Optiply staff member's token materially changes how much tenant-safety
   benefit this mode provides — confirm which one before relying on this as
   the primary safety argument for shipping with bring-your-own-token.
3. If client_credentials remains needed as a fallback, provision a distinct
   external-scoped Auth0 client rather than reusing the internal SDK's.
4. `for-atlas/` bug-report-style tracking was deliberately not carried over —
   this repo should track its own issues however Optiply tracks
   customer-facing SDK issues, not via the internal SDK's development log.

## FE-exact scope and re-pin to the production build (2026-11-16)

The owner decided the external SDK replicates the web app: it exposes exactly the
method + URL pairs the current FE production build sends. This replaced the
2026-09-18 rule ("the entire pinned configuration is the inventory; missing call
sites are not exclusion evidence") and the owner-confirmed continuity for HubSpot
identification, the app-host webshop lookups and the delivery-issues read.

How it was established, at FE `7237259e1a83ed749bd4c4eca5773f75b186cc44`
(`v2-last-deploy`, 2026-11-11; the SDK had been pinned to `a8ed3114`, 2026-09-17):

- Configuration diff against the old pin: 18 entries added (17 agent routes, among
  them the insight cards and feedback deletion, plus the HotGlue job status), 4
  removed (the legacy `optiplyIntegrations` routes).
- Call-site scan: every `getEndpointForResource` call in non-test TypeScript, the
  HTTP method its enclosing service method (or a same-file helper) sends, and
  whether that service method is referenced anywhere else. Two helpers pass the
  resource name through a variable (agent feedback, insight sub-card actions);
  they were resolved by reading the code. Judged per operation: kept if the build
  sends the operation's method on any of its resources. Same-URL pairs with a
  different method (a GET and a PATCH sharing a URL) are resource aliases, not gaps.
- Result: 18 operations never sent were removed (the 5 retired import-service
  operations had already been removed that day for a separate reason); 16 the
  build sends were added; 16 more configuration entries became FE-exact
  exclusions next to legacy auth and the retired import service. The scan found
  one removal the first pass missed: the app-host webshop list, which lived in the
  `x-optiply-origins` extension the first scan did not enumerate. The build lists
  webshops through the API-host route only.
- The build still wires the retired import service's two `use-csv` uploads; they
  stay excluded on the backend lead's retirement confirmation.
- The acceptance surface reads `configuration-acceptance.json` at the same
  production revision. The newer acceptance deploy (`0dde617f`, 2026-11-13) has 7
  entries production lacks or dropped (MFA, billing signup, Intercom), which would
  break the environments' one-resource-set parity check.
- Side finding for the FE team: the build calls three resource names that are not
  in its configuration (`invoiceMatching.v1.auditResult`,
  `invoiceMatching.v1.supplierMemory`, `promotionsGRPC.v1.update`).

## 2026-11-16: legacy v1 email templates excluded

After the FE-exact re-pin, the two legacy template writes (`webshopLegacy.v1.saveEmailTemplates`,
`updateEmailTemplates`) and their read (`fetchEmailTemplates`) were found wired only in
`src/app/core/api/email-templates/v1/email-templates.service.ts`, which no module of the
production build imports (only its spec). The owner decided that unreachable code does not count
as "sent"; the three became scope exclusions (242 -> 239 operations). The same check over every
`core/api` service found three other unimported services: `authentication/v2/auth-api` (already
excluded as legacy auth), `app-update` (no API resources), and `stock-level/v1/stock-history`,
the only FE path to `metrics.v1.timeSeries` (`GET /api/dashboard/v1/{webshopUuid}/graph/categories`,
an API-host read). That last one was left in pending an owner decision, since API consumers can
call it.

## 2026-11-16: reachability analysis of the production build

A TypeScript compiler-API analysis (type checker, not name matching) of FE `7237259e` traced every
`getEndpointForResource` call (248 sites, 248 tuple+method entries) through service entry points,
NGXS action dispatch sites (following chains across states), routed, rendered and dialog-opened
components, ag-grid cell renderers and injected context actions. 227 of the SDK's 239 operations
are sent from reachable code; the 12 that are not (13 resources) became exclusions, including
`metrics.v1.timeSeries`, left pending above. It found no reachable tuple without an operation and
no reachable excluded resource. It agreed with 19 hand-traced cases. It disagreed with the FE
team's 2026-10-22 inventory (`docs/frontend-endpoint-inventory` branch) on 15 rows, mostly code
drift since that snapshot. Limits: guards, roles, feature flags and template branches are not
evaluated.

The removal also exposed a fragile search ranking: "link predecessor" scored the predecessor
writes 6.57 against 6.56 for the linked-source operations, and losing one linked-source operation
flipped them. Rarity is now squared in `Spec.search`.

## 2026-12-16: one supplier link per product and supplier

On 2026-12-14 an agent proposed 50 `SupplierProductService_create` calls for one supplier on a
customer webshop; 47 answered HTTP 500 INTERNAL_ERROR. Each of those 47 products already had a
disabled, not deleted, link to that supplier, created by the webshop's integration; the 3 that
succeeded had none. The supply backend confirmed on 2026-12-16 that a second link to the same
supplier is refused by a database constraint unless the first is soft-deleted, and is evaluating
a 4xx (`already_exists`) in place of the 500.

Checked on the test webshop the same day, on one manual link (no coupling) that was disabled and
enabled again: `updateUsingUUID` takes `status` `"disabled"` / `"enabled"` in lower case and
refuses `"DISABLED"` with 400 CONSTRAINT_ERROR [1002]; once disabled, the link is missing from
`findLinkedSupplierProducts`, `findSupplierLinkedSupplierProducts` and `findAllSupplierProducts`
(whose total dropped by one) while `findOneSupplierProduct` reads it as `DISABLED`; and the
product stayed out of `findDisconnectedWebshopProducts` for that supplier, which lists products
by numeric `id`. That list is the pre-check in the create's `existing_link` contract. Not
checked: that a product with no link at all appears in it (the list held 9,059 products of that
webshop, which has no link to the supplier for most of them), and whether a soft-deleted link
counts as connected. No list read on these services honoured a filter on product or supplier id.

## Allowed values on write fields (2026-12-22, 0.7.0)

The spec's `minimum: 0` on lead time (2026-09-29, against negatives) still let a lead time of 0
through, while the web app allows 1-365. Write-body bounds now follow the web app's form limits
(frontend `v2`) and the services' own validation, and `body_value_problems` enforces `maximum`
and the exclusive flags. Lot size, MOQ, the backorder and lost-sales multipliers and service levels follow Optiply's
documented field rules; fixed costs at least 0 is conservative where the product rule is open.
Promotion uplifts are not bounded yet.

## Allowed values: the remaining write fields (2026-12-24, 0.8.0)

0.7.0 left promotion uplifts, supplier-product weight and volume, and the webshop-wide settings
unbounded. Their limits were read from the web app (`v2`, 2026-12-24); where screens differ the
loosest wins: only the promotion create panel limits an uplift (the editor and the per-product
screens save any number), and the app re-sends a stored weight or volume of 0. A number quoted
inside a `{"value": ...}` wrapper stays unchecked: the app's supplier-product batch update re-sends
every stored field quoted, and a stored out-of-range value must not block an edit of another field. Replaying the consuming agent's 4,423 checkable write bodies from
2026-09-22 to 2026-12-22 through 0.7.0 and 0.8.0 gave the same 18 refusals (12 of them the lead
time 0 writes of 2026-11-30): the new limits refuse none of those writes.

