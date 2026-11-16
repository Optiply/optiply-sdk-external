# Owner-directed SDK scope and contract continuity

Audience: SDK engineers and consuming agents. Source-only/owner-directed expected
behavior; no new live endpoint test, merge, release or installation is asserted.

The owner clarified the active SDK task: retain the HubSpot token and both webshop
entries with unchanged behavior; do not add legacy authentication; include
DeliveryServiceV2_findIssues. This supersedes their prior blocking disposition.

## Exact scope

- Preserve all 251 FE configuration entries as source accounting. Explicitly
  exclude only `auth.v2.token` (`https://app.optiply.com/api/auth/oauth/token`)
  from SDK operations. Do not exclude the confirmed app-host webshop entries or
  other app-host integrations merely because their routes originated in older code.
- 2026-11-16: also exclude the five entries of the retired import service
  (`importsGRPC.v1.findAll`, `importsGRPC.v1.findOne`, `importsGRPC.v1.retry`,
  `imports.v1.upload`, `imports.v1.uploadSuppliers`, all under `/api/import/v1`).
  The backend lead confirmed the service was retired when imports moved to HotGlue
  and is no longer running; live calls on 2026-11-14 returned 503 after about 10 s.
  The product-import and supply-import error-line reads are separate services and stay.
- The effective target is 245 resource entries / 227 distinct origin/path templates.
  The raw source contains 251 / 233. Reports show the exceptions separately.
- DeliveryServiceV2_findIssues is callable. Its historical 501/UNIMPLEMENTED
  observation remains advisory evidence, not a universal dispatch prohibition.
  `operator-enabled` does not mean `live-confirmed`.

## Request basis

- Webshop fetch-all: GET `https://app.optiply.com/api/webshop/v1/webshops`, no body,
  authenticated-user list, response `webshops` array.
- Webshop fetch-one: GET `https://app.optiply.com/api/webshop/v1/webshop/{id}`.
  `id` is an explicit numeric webshop ID, not the bound UUID. No body; response
  SingleWebshopResult, or 404. Source router/handler/model at
  [804da5624af8cd9b738391ba4774960cdfa7d3f6](https://github.com/Optiply/optiply-ms-webshop-service/tree/804da5624af8cd9b738391ba4774960cdfa7d3f6),
  owner-confirmed continuity. Timestamp/enum serialization not established by the
  source is not invented in the schema.
- HubSpot identification: owner-confirmed continuity applied to the recorded FE
  POST JSON `{email, firstName}` and nullable `{token}` response. The historical
  [FE request](https://github.com/Optiply/optiply-frontend-v2/blob/0b04689823048336399ac2e67f009afcf0bbef97/src/app/core/api/account/v2/account.service.ts#L144-L165)
  has a commented configured binding and an alternate proxy destination; this is
  not represented as independent proof of the present API gateway implementation.
  The owner's continuity confirmation supplies the intended configured binding.
  No embedded vendor credential is copied. The SDK uses its API authentication;
  identity-token results are library-only and withheld from generic MCP serialization.

## Same path, different hosts

API and app GET `/api/webshop/v1/webshops` are distinct operations, credentials and
response contracts. Swagger 2 cannot express both in one ordinary path/method slot.
The path-item `x-optiply-origins` extension carries the additional app-host operation;
SDK discovery, manifests, contract fingerprints and coverage checks enumerate it.
No fake URL or parameter is used to avoid the collision.

## Validation boundary

Mocked request tests prove dispatcher construction and protection, not server
availability. Whole-source inventory and approved-scope coverage are separate from
independent contract review, release approval and consumer installation. Existing
write approvals, tenant protection and credential safeguards remain in force.
