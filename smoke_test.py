"""Read-only first contact with the live API.

Everything in this SDK is validated against the spec and against backend source.
Nothing in it has made a real HTTP request. This script does that, in the safest
possible order, and answers in one run the questions no amount of source review
could settle:

  - is the base URL right?
  - does authentication work (your `optiply login` sign-in, or service credentials)?
  - which identity do these credentials resolve to, and what can it see?
  - what do real responses and real errors actually look like?
  - what are the real pagination defaults?

It calls only operations verified as `read-supported`, never a write, and stops
at the first failure with a diagnosis.

    optiply login && python smoke_test.py
    # or: OPTIPLY_CLIENT_ID=... OPTIPLY_CLIENT_SECRET=... python smoke_test.py
"""

from __future__ import annotations

import json
import sys

from optiply import OptiplyClient, params
from optiply.auth import AuthError
from optiply.client import OptiplyError


def show(label: str, value: object = "") -> None:
    print(f"{label:<34} {value}")


def step_token(client: OptiplyClient) -> str:
    print("\n[1/5] Token")
    show("identity", client.auth_mode)
    if client.auth_mode == "user_sign_in":
        show("signed in as", getattr(client._tokens, "email", None) or "(e-mail unknown)")
    try:
        token = client._tokens.token()
    except AuthError as exc:
        print(f"\nFAILED: {exc}")
        print("Run `optiply login`, or check OPTIPLY_CLIENT_ID / OPTIPLY_CLIENT_SECRET and the audience.")
        raise SystemExit(1)
    show("acquired", f"{len(token)} chars")
    payload = token.split(".")
    if len(payload) == 3:
        import base64

        body = payload[1] + "=" * (-len(payload[1]) % 4)
        try:
            claims = json.loads(base64.urlsafe_b64decode(body))
            show("subject", claims.get("sub", "—"))
            show("scopes", claims.get("scope", "(none in token)"))
            show("granted permissions", len(claims.get("permissions", [])) or "(none)")
        except Exception:
            show("claims", "(could not decode; not fatal)")
    return token


def step_webshops(client: OptiplyClient) -> list[dict]:
    print("\n[2/5] Webshops — confirms base URL, routing and identity scope")
    try:
        result = client.call("WebshopService_findAll")
    except OptiplyError as exc:
        print(f"\nFAILED: {exc}")
        print(f"status={exc.status} body={str(exc.body)[:300]}")
        if exc.status in (403, 401):
            print("Auth reached the gateway but was rejected — likely a scope problem.")
        elif exc.status == 404:
            print(f"Route not found. OPTIPLY_BASE_URL={client.base_url} may be wrong.")
        raise SystemExit(1)

    show("status", result.status)
    data = result.data if isinstance(result.data, dict) else {"raw": result.data}
    shops = next((v for v in data.values() if isinstance(v, list)), [])
    truncation = data.get("_truncated")
    show("webshops visible", truncation["total_items"] if truncation else len(shops))
    if truncation:
        show("note", f"SDK returned {truncation['items_returned']} of them")
    show("response keys", [k for k in data if k != "_truncated"][:8])
    if shops:
        show("first webshop fields", list(shops[0])[:10])
    return shops


def step_read(client: OptiplyClient, webshop_uuid: str) -> None:
    print("\n[3/5] A verified read — real response shape and pagination")
    operation = "SupplierService_findAll"
    show("verification", params.verification(operation))
    client.bind_webshop(webshop_uuid, source="smoke-test")

    required = [f["name"] for f in client.spec.body_fields(
        client.spec.get(operation).body_ref)["required"]]
    show("required body fields", required or "none")

    # POST-shaped list endpoints need a queryData envelope even for a first page.
    # Confirmed live 2026-09-10: the field is queryData.page (searchv1Page shape),
    # not queryData.pageable — that Spring-style shape does not exist on the wire.
    body = {"queryData": {"page": {"size": 5}}} if "queryData" in required else None
    show("sending body", json.dumps(body) if body else "none")
    try:
        result = client.call(operation, body=body)
    except OptiplyError as exc:
        print(f"  {operation} failed: {exc}")
        print(f"  raw body: {str(exc.body)[:400]}")
        print("  If this is a CONSTRAINT_ERROR, the queryData shape above is wrong —")
        print("  paste this output back and the envelope can be corrected.")
        return
    show("status", result.status)
    data = result.data if isinstance(result.data, dict) else {}
    for key, value in list(data.items())[:8]:
        show(f"  {key}", (f"list[{len(value)}]" if isinstance(value, list) else str(value)[:70]))
    page = next((v for k, v in data.items() if "page" in k.lower() and isinstance(v, dict)), None)
    if page:
        show("  pagination shape", json.dumps(page)[:120])


def step_error(client: OptiplyClient, webshop_uuid: str) -> None:
    print("\n[4/5] Error shape — what a failure actually looks like")
    try:
        client.call(
            "SupplierService_findOne",
            path_params={"webshop_uuid": webshop_uuid,
                         "supplier_uuid": "00000000-0000-0000-0000-000000000000"},
        )
        print("  unexpectedly succeeded for a nonexistent supplier")
    except OptiplyError as exc:
        show("status", exc.status)
        show("body", str(exc.body)[:200])


def step_summary(client: OptiplyClient) -> None:
    print("\n[5/5] Still unverified after this run")
    for line in (
        "write and destructive operations — untested by design",
        f"{len(params.UNVERIFIED_READS)} unresolved reads — no traced implementation",
        f"{params.NEVER_AUDITED_COUNT} operations outside the read audit entirely",
        "auth scopes per operation, beyond what the token claims show",
    ):
        print(f"  - {line}")


def main() -> None:
    try:
        client = OptiplyClient(allow_writes=False, allow_destructive=False)
    except (OptiplyError, AuthError) as exc:
        print(f"\nFAILED: {exc}")
        raise SystemExit(1)
    show("base url", client.base_url)
    step_token(client)

    shops = step_webshops(client)
    if not shops:
        print("\nNo webshops returned. Nothing further can be exercised read-only.")
        raise SystemExit(0)

    uuid = next(
        (s[k] for s in shops[:1] for k in s if "uuid" in k.lower() and isinstance(s[k], str)),
        None,
    )
    if not uuid:
        print("\nCould not find a UUID field in the webshop payload:")
        print(json.dumps(shops[0], indent=2)[:600])
        raise SystemExit(0)

    step_read(client, uuid)
    step_error(client, uuid)
    step_summary(client)
    print("\nRead-only smoke test complete. No writes were attempted.")


if __name__ == "__main__":
    main()
