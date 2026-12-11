# Optiply SDK (external)

Curated, customer/agent-safe edition of the Optiply internal API SDK. Read
`README.md` first for architecture and the approval/verification model. This
file holds the rules for working here, the scope rule and what to watch for.
The dated provenance and investigation log is in `docs/HISTORY.md`; new
write-ups go there, not here.

## Working rules

1. **Changes reach `main` through a reviewed PR, merged only with the owner's
   explicit OK.** optiply-agent's nightly vendor job (03:00,
   `scripts/sync_sdk_vendor.py` in that repository) re-vendors this
   repository's `main` and pushes a verified update straight to the agent's own
   `main`, which deploys its fast track, so a merge here ships downstream
   without further review.
2. **Every change regenerates the reference and the manifest in the same commit.**
   Run `python tools/export_reference.py --write` (the OpenAPI reference the help
   center renders, `reference/openapi.json`), then `python tools/sdk_update.py --write`
   and `python tools/sdk_update.py --check`;
   consumers verify every file against `UPDATE_MANIFEST.json` byte for byte
   (`UPDATING.md`).
3. **Run the offline tests before committing.** `python -m pytest tests`
   (`pip install -e . pytest anyio`, which keeps `mcp<2`); they never contact
   an API. URL parity against an independent FE catalog is
   `tools/check_production_parity.py` (`UPDATING.md`).
4. **Credentials come from the environment only.** Never accept them as
   function arguments, never write them to a file, never commit them. The one
   stored credential is a person's own sign-in (`optiply login`): its refresh
   token lives in the OS credential store via `keyring`, never in a file.
5. **Live calls run on the approved test webshop only** (`2d1495ff-2e85-4c0e-a82f-538ebfbc42bd`,
   `optiply-demo.ls`). The SDK does not gate writes; the calling agent owns
   customer approval, so a careless call changes real customer data.
6. **Never substitute one host for another.** A coincident path on a different
   host (API vs app, or the legacy `app.optiply.com`) is not the same endpoint.

## Scope and completion rule (FE-exact, 2026-11-16)

The SDK exposes exactly the HTTP method + URL pairs the **current FE production
build** sends, pinned to that build (API and app hosts). Keep an operation only
if the build sends its method on one of its resources from reachable code (a
service nothing imports sends nothing); add what the build sends
and the SDK lacks; a configured entry the build does not call becomes an
explicit scope exclusion with its reason. Every configuration entry stays
accounted for; methods, identifiers and transport come from the FE call sites
and reviewed contracts. Re-pin both surface files to the production build when
it changes. See `OPERATOR_SCOPE.md` for the current decisions and exclusions;
the older rules and dispositions in `docs/HISTORY.md` are historical. Merged-source
availability does not prove live API availability or consumer installation.
Consume the complete immutable merged revision with its manifest. Use an
independent full catalog against installed runtime discovery and request
regressions.

## Structure

- `api_swagger.json` is a **filtered** export: paths, `definitions` and the
  `tags` list pruned to what the retained operations reference. The internal
  operations' definitions do not exist in it at all; when regenerating, prune
  `tags` too (an earlier pass leaked every internal service name that way).
- `optiply/production_surface.json` (and `acceptance_surface.json`) hold the
  whole FE configuration catalog plus the scope exclusions, pinned to an FE
  revision; the routes are `production_surface.catalog()` of that file. URL
  presence never approves additional verbs or contracts.
- `optiply/params.py` was written for this repository: the identifier map, risk
  overrides and body contracts of the retained operations only.
- `optiply/read_audit.py` is generated (filtered from the internal SDK's
  source-reviewed audit). Do not hand-edit.
- `optiply/client.py`, `spec.py` and `auth.py` started as copies of the
  internal SDK's and have since diverged; a fix in one edition does not reach
  the other by itself, so check both.

## What to watch for

- **`base_url` is the API host, never the OAuth audience.**
  `https://api.optiply.com/internal` is the audience string; `OptiplyClient`
  raises on a `base_url` ending in `/internal`.
- **Environments are separated by token issuer**, not by the `aud` claim: an
  acceptance token carries the same audience as a production one.
- **A 404 on a webshop-scoped call usually means the identity lacks access to
  that `webshopUuid`**: the backend masks authorization failures as 404. Get
  the exact `webshopUuid` and `base_url` the caller used and check them against
  gateway logs before calling it an SDK or endpoint fault.
- **`read-supported` means "not yet proven against arbitrary inputs"**, not
  "known unreliable".
- **Bring-your-own-token narrows tenancy only for customer tokens.** An Optiply
  staff member's own login sees nearly every webshop, about as many as a shared
  service credential.

## Open items

1. If client_credentials remains needed as a fallback, provision a distinct
   external-scoped Auth0 client rather than reusing the internal SDK's.
2. Issues for this repository are tracked however Optiply tracks
   customer-facing SDK issues, not via the internal SDK's `for-atlas/` log.
