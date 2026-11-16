# Owner-directed SDK scope and contract continuity

Audience: SDK engineers and consuming agents. Source-only/owner-directed expected
behavior; no new live endpoint test, merge, release or installation is asserted.

## Current rule: FE-exact (owner decision, 2026-11-16)

The external SDK replicates how the web app does it. It exposes exactly the
HTTP method + URL pairs that the **current FE production build** sends, pinned
to that build: FE `7237259e1a83ed749bd4c4eca5773f75b186cc44` (tag
`v2-last-deploy`, deployed 2026-11-11). An operation is kept only if the build
sends its method on at least one of the operation's configured resources; a
configured entry the build does not call becomes an explicit scope exclusion.
URL presence in the configuration is no longer enough on its own.

This supersedes the 2026-09-18 rules: "missing call sites are not exclusion
evidence", and the owner-confirmed continuity for HubSpot identification, the
app-host webshop single lookup and the delivery-issues read. The FE production
build calls none of them, so they leave the SDK.

## Exact scope

- Preserve all 265 FE configuration entries (247 distinct origin/path templates)
  as source accounting. The effective target is 227 entries / 213 templates;
  reports show the 38 exceptions separately, never erased.
- 227 operations. Every non-excluded entry is bound to an operation the build
  sends; every excluded entry has none, and `call_resource` on it raises.
- Exclusions, each with its reason in both surface files:
  - `auth.v2.token`: legacy password authentication, owner exclusion.
  - The retired import service (2026-11-16): `importsGRPC.v1.findAll`,
    `importsGRPC.v1.findOne`, `importsGRPC.v1.retry`, `imports.v1.upload`,
    `imports.v1.uploadSuppliers`, all under `/api/import/v1`. The backend lead
    confirmed it was retired when imports moved to HotGlue; live calls on
    2026-11-14 returned 503 after about 10 s. The production build still wires
    the two `use-csv` uploads, so this exclusion stands on the retirement, not
    on FE-exact.
  - Not sent by the production build (FE-exact): `account.v2.fetchIntercomData`,
    `account.v2.generateIntercomToken` (the FE removed Intercom),
    `account.v2.getHubspotIdToken`, `agents.v1.insightSnooze`,
    `agents.v1.insightSubCardSnooze`, `deliveriesGRPC.v2.findAllIssues`,
    `proposedBuyOrdersGRPC.v2.findAllIssues`, `productImport.v1.fetchErrorLines`,
    `supplyImport.v1.fetchErrorLines`, `supplyGRPC.v1.createSupplier`,
    `supplyGRPC.v1.disconnectedWebshopProducts`, `supplyGRPC.v1.fetchSuppliers`,
    `supplyGRPC.v1.links`, `webshop.v1.fetchAll`, `webshop.v1.fetchOne`,
    `webshopLegacy.v1.parameters`.
  - Wired only in a service nothing imports (FE-exact, 2026-11-16):
    `webshopLegacy.v1.fetchEmailTemplates`, `webshopLegacy.v1.saveEmailTemplates`,
    `webshopLegacy.v1.updateEmailTemplates`. The build's v1 email-templates
    service (`src/app/core/api/email-templates/v1/`) is imported by no module but
    its own spec; templates moved to `emails.v1`. Code that is never imported
    sends nothing, so "the build sends it" means a reachable call site, not a
    wired service method.
  - Unreachable in the build (reachability analysis, 2026-11-16): a TypeScript
    type-checker trace from every `getEndpointForResource` call through service
    methods, NGXS action dispatch sites, routed and rendered components and
    injected context actions found these with no reachable path:
    `agents.v1.addStep`, `agents.v1.reorderSteps`, `agents.v1.deleteStep` (plan
    step actions never dispatched; step update stays), `metrics.v1.timeSeries`
    (service never imported), `emails.v1.updateDefaultTemplate` (no caller),
    `integrations.v1.updateLinkedSource` (never dispatched; the linked-sources
    read and create stay), `webshopLegacy.v1.dashboardCache` (state provided,
    load never dispatched), `supplyGRPC.v1.updateMultiple` (only the unused
    multi-supplier editor), `supplyGRPC.v2.batchCreateSupplierProducts` (no
    caller; the app links through `supplyGRPC.v1.createSupplierProduct`),
    `invoiceMatching.v1.match` and `invoiceMatching.v1.parseInvoice` (the app
    uses `matchAsync` and the file/header parse calls), `webshopGRPC.v1.associate`
    and `accountWebshop.v1.findAll` (never dispatched / no call site). The
    analysis does not evaluate guards, roles or feature flags; it proves a code
    path exists or not.
- Some kept operations also carry a resource alias the build never calls (for
  example `account.v2.findOneAccount` on the account update PATCH). The build
  sends that method + URL through the other alias, so the operation stays.

## Evidence basis

- FE configuration: `src/assets/configuration-production.json` and
  `configuration-acceptance.json` at the build above. The acceptance surface is
  pinned to the same revision so both catalogs keep the same resource set; the
  newer acceptance deploy (`0dde617f`, 2026-11-13) adds and removes entries that
  are not in production yet.
- FE call sites: every `ConfigStoreService.getEndpointForResource` call in the
  build's non-test TypeScript, with the HTTP method its enclosing service method
  (or a same-file helper it calls) sends, and a check that the service method is
  referenced elsewhere. Resource names passed through a variable were resolved by
  reading the code: the agent feedback helper (`feedback` POST, `feedbackRun`
  DELETE) and the insight sub-card helper (dismiss, complete and restore POSTs).
- New operations take their method, path, query and body from the FE call site
  and its request models; the agent-hosted routes were checked against the
  optiply-agent routers (`src/routers/insights.py`, `src/routers/feedback.py`).
  Risk follows the method: GET read, POST write, DELETE destructive.

## Validation boundary

Mocked request tests prove dispatcher construction and protection, not server
availability. Whole-source inventory and approved-scope coverage are separate from
independent contract review, release approval and consumer installation. Existing
write approvals, tenant protection and credential safeguards remain in force.
