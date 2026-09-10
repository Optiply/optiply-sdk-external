# Optiply SDK (external) — dev notes

Curated, customer/agent-safe subset of the full Optiply internal API SDK.
Read `README.md` first for architecture and the approval/verification model.
This file covers provenance, what to watch for, and what's still open.

## Provenance

Derived from the internal Optiply SDK (245 operations) by cross-referencing
every operation against the Optiply web application's own frontend source —
not by guessing from operation names. An operation is included here only if
it has a confirmed call site in the application. 154 of 245 operations
matched; the rest (internal-only processes, or too ambiguous to confirm one
way or the other) were excluded by default.

**Two categories of exclusion, worth telling apart:**

1. **High-confidence internal** (~49 operations) — converging evidence:
   absent from the application entirely, and either explicitly named for
   internal use (`Internal*Service`, `Auth*Service`), or part of a clean
   "trigger/recompute" pattern with zero exceptions across every service that
   has one, or legacy/broken and already superseded.
2. **Ambiguous, defaulted to excluded** (~44 operations) — some of these are
   very likely real product features that just didn't get a confirmed call
   site from static analysis (the frontend evidence has real gaps — it's
   source citation, not runtime tracing). The single strongest candidate for
   re-inclusion: **`SupplierService_create`/`_delete`** — adding/removing a
   supplier is about as fundamental a customer action as exists in this API,
   and its absence here is much more likely an evidence gap than a real
   product limitation. If you confirm customers do this in the app, add both
   operations back (they're already fully specified and live-tested working
   in the internal SDK's `params.py`).

**When in doubt about re-including something, verify against the
application's actual behavior, not against this SDK's own confidence level**
— the exclusion defaults here are a starting point, not a final audit.

## What's genuinely verified vs. carried over

Wire-format contracts, risk classifications and pagination behavior in
`params.py` are carried over from the internal SDK's live testing — the
underlying API behavior doesn't change based on which SDK calls it. What's
*not* re-verified: whether every included operation behaves identically when
called with a different (external-scoped) credential than the one used
during internal testing. If Optiply provisions a distinct external-scoped
Auth0 client (see README's Credentials section), re-run the smoke test and a
sample of writes against it before treating this as production-ready.

## Structural notes

- `api_swagger.json` here is a **filtered** export — paths and `definitions`
  pruned to only what the 154 included operations reference. It is not
  simply the internal SDK's spec with entries hidden; the internal
  operations' definitions do not exist in this file at all.
- `optiply/params.py` was rewritten for this repo, not copied verbatim — it
  carries only the identifier map, risk overrides, and body contracts
  relevant to the 154 included operations, with internal-only investigation
  narrative stripped in favor of the underlying technical facts (wire
  formats, required fields, safety gaps).
- `optiply/read_audit.py` is generated (filtered from the internal SDK's
  source-reviewed audit) — do not hand-edit.
- `optiply/client.py`, `spec.py`, `auth.py` are copied from the internal SDK
  unmodified — this plumbing is generic and doesn't hardcode an operation
  list.

## Open items

1. Resolve the ~44 ambiguous exclusions against actual product knowledge —
   see the provenance section above.
2. Provision a distinct external-scoped Auth0 client and re-verify against it.
3. `for-atlas/` bug-report-style tracking was deliberately not carried over —
   this repo should track its own issues however Optiply tracks
   customer-facing SDK issues, not via the internal SDK's development log.
