# Quickstart

```bash
cd optiply-sdk-external
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

optiply login          # sign in with your Optiply account (or: optiply login --device)
python smoke_test.py
```

`optiply login` signs you in through login.optiply.com and keeps the sign-in in
your OS credential store; the SDK and its MCP server then act as you. Service
credentials (`OPTIPLY_CLIENT_ID` / `OPTIPLY_CLIENT_SECRET`) and a pasted
`OPTIPLY_BEARER_TOKEN` still work and take precedence (README "Authentication").

`smoke_test.py` is **read-only**. It calls only operations verified as
`read-supported`, never a write, and stops at the first failure with a
diagnosis rather than a traceback.

## Once the smoke test passes

```bash
python -m optiply.mcp_server          # full access; your agent owns approval
python -m optiply.mcp_server --read-only
```

MCP client config (after `optiply login`, no credentials are needed here; add
`OPTIPLY_CLIENT_ID` / `OPTIPLY_CLIENT_SECRET` to `env` only for service credentials):

```json
{
  "mcpServers": {
    "optiply": {
      "command": "python",
      "args": ["-m", "optiply.mcp_server"],
      "env": {
        "OPTIPLY_SPEC_PATH": "/absolute/path/to/api_swagger.json",
        "OPTIPLY_BASE_URL": "https://api.optiply.com"
      }
    }
  }
}
```

## What's here

| Path | What it is |
|---|---|
| `optiply/` | The SDK — spec registry, auth, transport, MCP server |
| `smoke_test.py` | Read-only first contact with the live API. Start here. |
| `api_swagger.json` | The curated spec — 150 customer/agent-safe operations |
| `README.md` | Architecture, safety model, verification status |
| `IDENTIFIERS.md` | Which identifier every operation needs |
| `CLAUDE.md` | How this SDK was derived, and what's still open |

## Known limits

- Verification is operation-specific; inspect the current operation description.
  Production-configuration coverage is not live verification.
- 150 of the full internal API's 245 operations are present here by design —
  see `CLAUDE.md` for what was excluded and why.
- Writes/destructive operations vary in verification status — check
  `optiply_describe_effect` before calling one your agent hasn't used before.
