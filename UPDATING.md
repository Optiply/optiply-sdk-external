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

## Maintainer gate

Run `python -m unittest discover -s tests`, then `python tools/sdk_update.py --write`
and `python tools/sdk_update.py --check`. Manifest generation is candidate creation,
not review approval. Build/install the wheel separately and inspect its contents.
Do not use the live-client smoke script in unattended production validation.
A failed boundary or source check leaves the last reviewed SDK in use.
