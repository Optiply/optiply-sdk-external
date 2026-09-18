# Pull-only SDK updates

Owner: Atlas. Audience: SDK maintainers and consuming agents; not customer HelpSite.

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

## Version 0.1.1 candidate

Adds bundled-spec loading, deterministic full-source manifests and offline update
checks. The external edition pins its existing spec to prevent accidental loading
of a different API surface. No API route, request/response schema, authentication
flag or source/live verification date is promoted by this packaging change.
The manifest retains the original SDK source revision and says when deployed API
compatibility has not been established. Do not treat an available packaging update
as a new claim that every API operation was retested against production.

## Acceptance-report follow-up (2026-09-17)

Adds scoped contract guidance and offline regressions; specs and API surface stay
unchanged. Transport failures for mutations now carry an explicit unknown-outcome
warning and structured `retry_safe: false` in the existing error body. No retry,
authentication, approval or tenant policy is relaxed. See ACCEPTANCE_CONTRACTS.md.
This remains a review candidate, not deployed-compatibility or release approval.

## Version 0.2.0 candidate — production configuration ceiling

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

## Version 0.3.0.dev0 — whole-file reconciliation candidate

This candidate is **not a release and not 100% complete**. The pinned production
file contains 251 resource entries / 233 distinct host-path templates across both
API and application hosts. The candidate indexes 247 reviewed operations covering
230 templates. The complete catalog is retained, including unresolved entries.

Open source-contract rows:
- `account.v2.getHubspotIdToken`: no verified current method/request contract.
- `webshop.v1.fetchAll` and `webshop.v1.fetchOne`: current configured app-host
  resources have no reviewed current method contracts. Historical source is not a
  live availability guarantee.
- `auth.v2.token` has a declared legacy GET contract but sends a user password in
  query parameters using separate Basic client authentication. Generic execution
  and previews fail closed; secret-safe library transport requires separate review.

New request support includes app-host routing, multipart uploads, lossless binary
responses and library SSE iteration. App-host calls require an explicit
`app_bearer_token` (or `OPTIPLY_APP_BEARER_TOKEN`); API credentials are never silently
forwarded to the application host. Agent operations that declare `X-User-UUID`
require `user_uuid` / `OPTIPLY_USER_UUID`; the webshop header is tied to the actual
request path. Existing approval flags and unknown-write/no-blind-retry behavior
remain. No production calls were used to validate this candidate.

Use `client.spec.resource("integrations.v1.uploadFile")` to inspect its contract.
`client.call_resource(..., method="POST", path_params=..., files={"data":
("example.csv", csv_bytes, "text/csv")})` sends the multipart upload. No local
filename is opened implicitly. MCP file input is a list of objects with `field`,
`filename`, `content_base64`, and optional `content_type`; previews omit file bytes.
API resource aliases are URL bindings and require an explicit method; never infer
an update from a configuration key whose URL also supports a read. For SSE, use
`client.stream(operation_id, ...)` and close the iterator on cancellation. Generic
`call()` does not buffer a stream indefinitely. Binary `.data` is bytes; MCP-safe
`to_dict()` encodes it as base64 and preserves content type.

Whole-file validation must use a separately acquired, sanitized full catalog:

```text
python tools/check_production_parity.py --expected-catalog /outside-sdk/full-production-catalog.json --expected-contracts /outside-sdk/source-reviewed-contracts.json --report /outside-sdk/parity.json
```

Run it using the clean installed wheel's Python, not an accidentally imported old
SDK. It must fail while configured rows or declared transport blockers remain;
unit-test or manifest success does not override that failure. An open PR is not
merged SDK availability. This candidate's rollback is the complete merged
`e3b22087365a8e0e839939a96d3bf5eefab41e5e` snapshot; never mix individual files.

### Review hardening and remaining boundaries

- API bearer credentials are restricted to the configured HTTPS production origin;
  acceptance/custom host substitutions are not part of this production-only SDK.
  Path normalization cannot redirect an operation to another route. OAuth secrets
  are restricted to the reviewed login token URL. Redirects
  are never followed with either credential. Custom authentication endpoints need
  their own reviewed contract; changing an environment variable is not that review.
- Verified UUID tenant binding is strict by default, including the misleading
  webshopId settings slot. Previews expose explicit advisory-mode warnings;
  path/query/body identity conflicts are rejected regardless of that mode.
- Invoice form metadata preserves FE-unconditional fields and the exclusive
  ingested-invoice branch. PDF and JSON may coexist. This is not invented backend
  cardinality validation.
- Linked source/target reads preserve the FE config=true query. Configuration and
  credential-bearing integration operations are library-only: generic MCP dispatch
  is blocked, previews hide their bodies, and serialized results/errors withhold
  sensitive content. Secure application code can consume the native result in-process.
- The parity CLI cannot report readiness from URLs alone. It requires independent
  source-reviewed contract expectations, checks resource aliases and referenced
  schema fingerprints, and reports known runtime and MCP-only blockers. Do not
  manufacture the expected baseline from the candidate itself.
- The inherited DeliveryServiceV2_findIssues live-broken guard remains in place;
  it needs scoped revalidation by its runtime owner, not silent deletion to make
  a readiness check green. The three missing current contracts and legacy-token
  boundary remain open. No complete contract baseline or publication approval is
  asserted by this candidate.

## Maintainer gate

Run `python -m unittest discover -s tests`, then `python tools/sdk_update.py --write`
and `python tools/sdk_update.py --check`. Manifest generation is candidate creation,
not review approval. Build/install the wheel separately and inspect its contents.
Do not use the live-client smoke script in unattended production validation.
A failed boundary or source check leaves the last reviewed SDK in use.
