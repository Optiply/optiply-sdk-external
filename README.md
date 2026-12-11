# Optiply SDK (external)

**Using the SDK?** Install it, sign in with your own Optiply account, and follow
the guide at https://help.optiply.com/developers/guides/python-sdk-and-mcp-server:

```bash
pip install "git+https://github.com/Optiply/optiply-sdk-external"
optiply login
```

Every operation, with its parameters, body, response and risk, is in the OpenAPI 3.1
reference [`reference/openapi.json`](reference/openapi.json), generated from the SDK itself.

The rest of this README describes how the SDK is built and maintained.

A Python SDK and MCP server targeting **all and only the reviewed FE endpoint
inventory**, with paired production/acceptance routing.
The production configuration remains the canonical operation-contract catalog;
acceptance uses the corresponding configured API and application routes.
The full sanitized inventory is bundled; a missing method contract stays visible
instead of silently removing the resource.

Maintainers and consuming agents: consume the complete merged revision with its
manifest (`UPDATING.md`). Source availability does not certify live API
availability.
Since 2026-11-16 the SDK is **FE-exact**: it exposes exactly the method + URL
pairs that the web app's current production build sends (FE `7237259e`,
2026-11-11). It retains all 265 configuration entries for accounting and
exposes 227 operations for the 227-resource approved target. The 38 explicit
exceptions are legacy authentication (`auth.v2.token`), the five entries of the
retired import service (`/api/import/v1`), and 32 entries the production build
does not send from reachable code (Intercom, HubSpot identification, the app-host
webshop lookups, delivery/proposed issue lists, import error lines, the legacy v1
email templates, unused plan-step and invoice-matching calls, the v1/v2 supplier-
product batch writes and others). See
`OPERATOR_SCOPE.md` and `UPDATING.md`.
No production calls or deployed compatibility certification are implied.

An operation outside the configuration is excluded even if it exists internally.
Configuration presence does not grant permission to execute an admin, credential,
write or destructive operation. Existing caller approval and backend authorization
boundaries remain. The full internal API is not exported wholesale.

## Why it's built this way

Generating one MCP tool per operation would give an agent hundreds of tools to choose
between, which degrades tool selection and floods context with schemas.
Instead the server exposes a small, fixed set of discovery/dispatch tools
plus a handful of curated shortcuts for the operations agents reach for most.
The agent discovers what it needs, inspects the schema, then calls it.

```
optiply/
  spec.py         # indexes all operations, resolves $refs, classifies risk
  auth.py         # service credentials (client_credentials) and pasted tokens
  login.py        # `optiply login`: browser/device sign-in, OS credential store
  cli.py          # the `optiply` command (login, status, logout)
  client.py       # one generic call() for every operation, with gating
  params.py       # canonical identifier map, risk overrides, wire-format contracts
  identifiers.py  # generates IDENTIFIERS.md
  mcp_server.py   # the agent-facing tools
```

## Tools

Discovery and dispatcher:

| Tool | Purpose |
|---|---|
| `optiply_list_services` | Service groups with operation counts |
| `optiply_search_operations` | Keyword search across all operations |
| `optiply_list_operations` | Every operation in one service |
| `optiply_describe_operation` | Full signature: path, query, body, response |
| `optiply_call` | Execute any operation, with gating and dry-run |
| `optiply_list_webshops` | Discovery of associated webshops |
| `optiply_bind_webshop` | Bind the session to a webshop |
| `optiply_describe_effect` | Risk + required fields, for approval prompts |
| `optiply_audit_status` | Read verification status, live and source-audited |
| `optiply_session_info` | Current base URL, webshop, permissions |
| `optiply_list_identifiers` | The canonical identifier model |

Curated read shortcuts, each pre-filling the confirmed `queryData.page`
pagination envelope:

| Tool | Wraps |
|---|---|
| `optiply_list_suppliers` | `SupplierService_findAll` |
| `optiply_list_webshop_products` | `WebshopProductService_findAll` |
| `optiply_list_supplier_products` | `SupplierProductService_findAllSupplierProducts` |
| `optiply_list_buy_order_concepts` | `BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews` |
| `optiply_list_proposed_orders` | `ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews` |
| `optiply_list_promotions` | `PromotionServiceV2_findAll` |
| `optiply_list_product_issues` | `WebshopProductService_findProductsIssues` |
| `optiply_get_purchase_advice` | `ProposedBuyOrderServiceV2_findPurchaseAdvice` |
| `optiply_get_stock_forecast` | `StockForecastService_GetProductStockForecastTimeSeries` |
| `optiply_get_sales_history` | `SalesGraphService_FetchGraph` |

All curated shortcuts are reads. Writes go through `optiply_call` +
`optiply_describe_effect` — there is no shortcut around the
approval-disclosure flow for anything that mutates data.

## Acceptance contract guidance

See [ACCEPTANCE_CONTRACTS.md](ACCEPTANCE_CONTRACTS.md) for operation-specific
notes wrappers, supplier-product full-object updates, pagination and unknown-write
reconciliation. Acceptance report outcomes are scoped, not production certification.

## Approval model

The calling agent owns customer approval, so the SDK **discloses rather than
blocks**. Every result carries a `risk` field (`read` / `write` /
`destructive`); `optiply_describe_effect` returns risk, required identifiers
and required body fields so the agent can render an approval prompt without a
round trip. `dry_run=True` shows the exact request that would be sent without
sending it.

Write-approval flags `--read-only`, `--no-destructive` and
`--require-confirmation` remain optional. Verified UUID tenant bindings are strict
by default; explicitly rebind before switching webshop. This is not a substitute
for backend authorization or proof that an unmapped numeric ID belongs to a UUID.

## Tenant safety

`WebshopService_findAll` returns webshops associated with the authenticated
identity. Association is not authorization — a shared service identity may be
associated with many tenants. The SDK enforces binding rather than relying on
wording:

- An unbound session refuses webshop-scoped calls rather than guessing.
- A call whose verified webshop UUID differs from its binding is rejected,
  including previews. The library-only explicit `strict_tenant=False` option
  retains advisory warnings; the MCP server stays strict. Conflicting identifiers
  across path/query/body are rejected independently of that option.

## Verification status

`risk` says what an operation does; `verification` says how well that is
established — a low-risk read can still have no traced implementation. Query
`optiply_audit_status` for the current counts. No row is production-verified
across arbitrary tenants or input shapes, and none is marked customer-safe by
default — `verification` and `risk` together are what an agent should use to
decide whether to proceed without asking, not either alone.

Known-broken operations (confirmed via live testing, not just source review)
are refused pre-flight by `optiply_call` — see `KnownBroken` in `client.py` —
rather than spending a round trip on a call already known to fail.

## Setup

```bash
pip install "git+https://github.com/Optiply/optiply-sdk-external"   # or, in a clone: pip install -e .
# update later: pip install --upgrade --force-reinstall "git+https://github.com/Optiply/optiply-sdk-external"
optiply login                    # your own Optiply account (or: optiply login --device)
optiply-mcp --read-only          # MCP server; drop --read-only to allow changes
```

The spec is bundled, so no `OPTIPLY_SPEC_PATH` is needed. MCP client config,
with the full path to `optiply-mcp` in your virtual environment:

```json
{
  "mcpServers": {
    "optiply": {
      "command": "/full/path/to/venv/bin/optiply-mcp",
      "args": ["--read-only"]
    }
  }
}
```

For service credentials instead of a sign-in, set `OPTIPLY_CLIENT_ID` and
`OPTIPLY_CLIENT_SECRET` in the server's `env` (see "Authentication" below).
In library use, `allow_writes=False` refuses writes only: also pass
`allow_destructive=False` to refuse deletes and externally visible actions.

Credentials/tokens are read from the environment only, or passed to
`OptiplyClient(...)` directly in library use. They are never MCP tool
arguments, so an agent cannot see or echo them. See "Authentication" below —
the `OPTIPLY_CLIENT_ID`/`SECRET` shown here is the client_credentials mode;
if the calling agent already has the end user's own token per request,
library use with `bearer_token=`/`set_bearer_token()` fits a per-request
token better than env vars set once at process startup.

## Library use

```python
from optiply import OptiplyClient

with OptiplyClient(default_webshop_uuid="...", allow_writes=False, allow_destructive=False) as c:
    print(c.call("SupplierService_findAll", body={"queryData": {"page": {"size": 5}}}).data)
```

## Production and acceptance routing

Select the environment once when constructing the client:

```python
client = OptiplyClient(
    base_url="https://api-accept.optiply.com",
    bearer_token=acceptance_api_token,
    app_bearer_token=acceptance_app_token,  # needed only for app-host operations
)
```

`https://api.optiply.com` remains the default; `OPTIPLY_BASE_URL` is the environment
variable equivalent. For M2M, pass credentials registered in the selected tenant,
with `token_url="https://optiply-staging.eu.auth0.com/oauth/token"` for acceptance
(or set `OPTIPLY_TOKEN_URL`). The shared default audience is unchanged.
No credentials are automatically reused across environments. Create a new client
to switch; opaque bearer tokens remain the caller's responsibility.

Routing follows the pinned production/acceptance FE catalogs, not a global string
replacement. API paths match, but acceptance app calls use
`https://dashboard.acceptance.optiply.com` and 91 app resource paths differ
(including `edge`/`v3-edge` paths). App tokens stay separate from API tokens.
`effect()` and dry-run show the selected origin/path; raw spec discovery is the
canonical production contract catalog. Both environments expose the same reviewed
227 operations; the 38 scope exclusions (see `OPERATOR_SCOPE.md`) stay excluded in both. Arbitrary hosts,
HTTP, redirects and cross-environment M2M endpoint mismatches are rejected.

Acceptance routing has offline routing evidence, not a fresh live-service test.
See `UPDATING.md` for source pins and rollback.

## Authentication

Three modes. The client uses the first one present: an explicit bearer token,
then service credentials, then the person signed in with `optiply login`.

### Sign in with your Optiply account (customers)

```bash
optiply login            # opens login.optiply.com in your browser
optiply login --device   # no browser on this machine: confirm a code on another device
optiply status           # who is signed in
optiply logout           # revoke and forget the sign-in
```

This is the same Optiply login page as the web app and the Optiply MCP. The SDK
then calls the API with your own token, so the backend applies your own roles
and webshop access. Nothing to configure: no client id, no secret.

- Browser sign-in uses the authorization code flow with PKCE and a loopback
  redirect to `http://127.0.0.1:8765/callback` (8766 and 8767 if that port is
  busy). `--device` uses the device authorization flow.
- Only the refresh token and your e-mail are stored, in the operating system's
  credential store (macOS Keychain, Windows Credential Manager, Secret Service
  on Linux) via `keyring`. Access tokens stay in memory. Refresh tokens rotate
  on every use, expire after 30 days unused and after 90 days at most; then run
  `optiply login` again.
- Several programs can use one sign-in at the same time (an MCP server in two
  assistants, a script): refreshes take turns through a lock file in
  `~/.cache/optiply-sdk/` (`%LOCALAPPDATA%\optiply-sdk` on Windows), which holds
  no credential, and always start from the stored token.
- Signing in again replaces and revokes the previous sign-in on that machine.
  `optiply logout` revokes and forgets it; if revocation cannot reach Auth0, it
  says so and still forgets it locally.
- The signed-in token also serves app-host operations, as in the web app.
  Service credentials and pasted API tokens are still never sent to the app host.
- Production only for now: the acceptance tenant has no sign-in app yet.
- On a server without a secure credential store, `optiply login` refuses before
  you sign in (a plain-file keyring backend counts as none); use
  `OPTIPLY_BEARER_TOKEN` or service credentials instead.

### Recommended for this SDK: the end user's own token

If the calling agent already receives the logged-in user's own
frontend-issued access token on every request it handles (the same token
the Optiply web app sends to `api.optiply.com` /
`api-accept.optiply.com` — not an ID token), pass it straight through:

```python
client = OptiplyClient(bearer_token=the_users_jwt, base_url="https://api.optiply.com")
```

or set `OPTIPLY_BEARER_TOKEN`. For an **ordinary customer's own token**, this
is the strongest tenant boundary available: it can only ever reach the
webshops that specific real user actually belongs to, enforced by the
backend's own authorization for their identity — not by this SDK's
application-level webshop binding. It also naturally keeps the agent within
whatever that real user is permitted to do — an ordinary customer's own token
won't carry elevated grants an admin-only action needs, the same way it
wouldn't in the web app itself. `optiply_bind_webshop` is still useful for
scoping *which* of that user's webshops the current task is about (one user
can belong to more than one), just not as the last line of defense against a
shared credential reaching the wrong tenant, because there is no shared
credential in this mode.

**Confirmed, and worth qualifying**: this narrowing does not hold the same
way for an *Optiply staff member's* own token: tested with a real employee
login, it saw almost as many webshops as a shared service credential. Staff identities apparently carry broad cross-customer
visibility through employee-level access, separate from the API-client grant
this SDK otherwise depends on. The tenant-safety argument above is about
*whose* token gets passed in — confirm this SDK actually receives an
ordinary customer's token, not an Optiply employee's, before relying on it as
the primary safety mechanism.

The SDK cannot refresh a token it didn't mint itself — call
`client.set_bearer_token(fresh_token)` with each new incoming user request
rather than reconstructing the client (and reparsing the spec) every time.
Reusing a token this SDK has already had rejected once, without replacing it,
raises `AuthError` (`{"error": "auth_expired", ...}` from the MCP tools). A
fresh token's *first* 401 (wrong environment, revoked, actually expired — the
server doesn't distinguish these for us) surfaces as a normal `OptiplyError`
carrying the real `status`/`body` from the gateway, not a generic message —
see "Acceptance vs. production" below for why that distinction matters.

### Acceptance vs. production

Confirmed live, with a real token issued by logging into acceptance and one
minted for production: **the gateway separates environments by the token's
issuer (which Auth0 tenant signed it), not by the `aud` claim.** The
acceptance-issued token in this test carried the exact same audience string
(`https://api.optiply.com/internal`) as a production token — matching
audience alone was not what let it through. It worked against
`api-accept.optiply.com` and was correctly rejected by `api.optiply.com`
(`401 Authentication failed`); a production service credential pointed at
`api-accept.optiply.com` was likewise rejected, with a different, more
specific message (`401 Jwt issuer is not configured`). So: a token issued by
logging into acceptance works for this SDK against acceptance the same way a
production login's token works against production — just make sure `base_url`
is the host that matches wherever the token's login actually happened, since
inspecting the `aud` claim yourself won't tell you which environment a token
is good for.

**`base_url` is a bare host — never the OAuth audience.** The two happen to
look alike (`https://api.optiply.com` vs. the audience
`https://api.optiply.com/internal`), which has already caused a downstream
agent to pass the audience string as `base_url` and get an unexplained 404 on
every single call (empty body, gateway routing miss — not an application
error). `OptiplyClient` now raises immediately if `base_url` ends with
`/internal`, but the rule is worth stating plainly: `/internal` is never part
of the request path.

An earlier version of this SDK's 401-retry logic masked exactly this
diagnostic: any first 401 with a `BearerToken` came back as the generic
"likely expired or revoked" `AuthError`, regardless of the real reason. Fixed
2026-09-10 — see `client.py`'s retry-on-401 handling in `call()`.

### Alternative: a dedicated service credential

`OPTIPLY_CLIENT_ID`/`OPTIPLY_CLIENT_SECRET` (client_credentials) if there's no
per-user token available — e.g. a background job with no "current user"
context. This repository intentionally does not assume which Auth0 client
credentials it runs with in this mode. For a genuine security boundary
between this external SDK and Optiply's internal API surface, use a distinct
Auth0 client provisioned with only the permission scopes the operations
here actually need — not the credentials used by the internal SDK. A
code-level split (this repo not containing the internal operations'
definitions at all) controls discoverability; a credential/scope-level split
is what stops a direct HTTP call to an internal-only endpoint from succeeding
even if attempted. Passing both `bearer_token` and `credentials` raises —
pick one identity per client.

## Pagination

Every POST-shaped list endpoint takes `queryData.page` — see
`params.QUERY_DATA_CONTRACT` for the confirmed shape and gotchas. This is not
what the swagger export's field descriptions suggest; it was recovered by
resolving the `v1QueryData` definition directly and confirmed live across
four different backend services.

## Identifiers

The export spells the same identifier several different ways
(`webshopUuid`/`webshopUUID`) and uses a bare `{uuid}` on some routes where
the meaning changes per endpoint. `optiply/params.py` maps every path
parameter this SDK uses to one canonical name — see `IDENTIFIERS.md` for the
full table. Pass canonical names (`webshop_product_uuid`) or either spec
spelling; both resolve to the same slot.

## Regenerating

```bash
python -m optiply.identifiers api_swagger.json   # IDENTIFIERS.md
```

## Versioned updates

See [UPDATING.md](UPDATING.md) for the pull-only manifest, complete snapshots,
clean-environment installation and rollback. The package bundles its matching
API spec; `--spec` / `OPTIPLY_SPEC_PATH` is optional. API-surface review and publication readiness are separate from
successful local packaging checks.

### Temporary preferred-supplier switch rule

Use `SupplierProductService_updateUsingUUID` per new preferred supplier product
to switch a product away from an existing preferred supplier. Do not put that
switch in `SupplierProductService_batchUpdateSupplierProducts`; keep batch updates
for other fields. See [the temporary rule and evidence scope](ACCEPTANCE_CONTRACTS.md#temporary-rule-switch-a-products-preferred-supplier-2026-12-07).
