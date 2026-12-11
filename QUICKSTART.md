# Quickstart

```bash
git clone https://github.com/Optiply/optiply-sdk-external
cd optiply-sdk-external
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

optiply login          # sign in with your Optiply account (or: optiply login --device)
python smoke_test.py
```

`optiply login` signs you in through login.optiply.com and keeps the sign-in in
your OS credential store; the SDK then acts as you. Service
credentials (`OPTIPLY_CLIENT_ID` / `OPTIPLY_CLIENT_SECRET`) and a pasted
`OPTIPLY_BEARER_TOKEN` still work and take precedence (README "Authentication").

`smoke_test.py` is **read-only**. It calls only operations verified as
`read-supported`, never a write, and stops at the first failure with a
diagnosis rather than a traceback.

## Once the smoke test passes

```python
from optiply import OptiplyClient

with OptiplyClient(default_webshop_uuid="YOUR-WEBSHOP-UUID",
                   allow_writes=False, allow_destructive=False) as client:
    print(client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 5}}}).data)
```

Customer guide: https://help.optiply.com/developers/guides/python-sdk-getting-started.
Every operation: https://help.optiply.com/developers#sdk. For an AI assistant,
connect the Optiply Agent instead: https://help.optiply.com/article/optiply-agent-claude-and-slack.

## What's here

| Path | What it is |
|---|---|
| `optiply/` | The SDK — spec registry, auth, transport, operation descriptions |
| `smoke_test.py` | Read-only first contact with the live API. Start here. |
| `api_swagger.json` | The bundled spec — the 227 operations the production web app sends |
| `README.md` | Architecture, safety model, verification status |
| `IDENTIFIERS.md` | Which identifier every operation needs |
| `OPERATOR_SCOPE.md` | Which web-app operations are in scope, and why the rest are excluded |
| `UPDATING.md` | What changed in each version, and how consumers update |

## Known limits

- Verification is operation-specific; inspect the current operation description.
  Production-configuration coverage is not live verification.
- The SDK covers exactly the 227 operations the current production web app
  sends; the 38 scope exclusions and their reasons are in `OPERATOR_SCOPE.md`.
- Writes/destructive operations vary in verification status — check
  `optiply_describe_effect` before calling one your agent hasn't used before.
