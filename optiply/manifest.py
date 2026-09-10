"""Emit the artifacts source-review needs to certify this SDK's classification.

Produces:
  operation-manifest.csv  — all 245 operations with risk and its basis
  pageable-definitions.md — the five Pageable variants, expanded

Run: python -m optiply.manifest path/to/api_swagger.json [-d outdir]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path

from . import params
from .spec import _words, load_spec

PAGEABLE_DEFINITIONS = [
    "apiwebshopv1Pageable",
    "searchv1Page",
    "servicesaccountapiv2Pageable",
    "servicespromotionsapiv1Pageable",
    "servicessupply_serviceapiv1Pageable",
]


def _basis(operation_id: str, method: str) -> str:
    if operation_id in params.RISK_OVERRIDES:
        return "source-verified override"
    if method == "get":
        return "GET"
    verb = (_words(operation_id.split("_", 1)[-1]) or [""])[0]
    return f"leading verb '{verb}'"


def write_manifest(spec_path: str, outdir: Path) -> list[Path]:
    spec = load_spec(spec_path)
    outdir.mkdir(parents=True, exist_ok=True)

    manifest = outdir / "operation-manifest.csv"
    with open(manifest, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "operation_id", "service", "method", "path", "risk", "risk_basis",
            "verification", "side_effects",
            "admin_gated", "deprioritized", "prefer_instead", "identifiers",
            "required_body_fields", "unmarked_body_fields",
        ])
        for op in sorted(spec, key=lambda o: o.operation_id):
            fields = spec.body_fields(op.body_ref)
            stale = params.deprioritized(op.operation_id)
            legacy = params.legacy_note(op.operation_id)
            writer.writerow([
                op.operation_id, op.service, op.method.upper(), op.path, op.risk,
                _basis(op.operation_id, op.method),
                params.verification(op.operation_id),
                params.side_effects(op.operation_id) or params.audit_gap(op.operation_id) or "",
                op.operation_id in params.ADMIN_GATED,
                bool(stale),
                (stale or {}).get("prefer") or (legacy or {}).get("prefer") or "",
                "|".join(h["name"] for h in op.path_param_hints()),
                "|".join(f["name"] for f in fields["required"]),
                "|".join(f["name"] for f in fields["unknown"]),
            ])

    pageable = outdir / "pageable-definitions.md"
    lines = [
        "# Pageable definitions",
        "",
        "The five pagination shapes in the export. Requested for cross-referencing",
        "which endpoints use which mechanism, and what the backend defaults and",
        "maximum page sizes are.",
        "",
    ]
    for name in PAGEABLE_DEFINITIONS:
        definition = spec.definitions.get(name)
        lines += [f"## `{name}`", ""]
        if definition is None:
            lines += ["Not present in this export.", ""]
            continue
        lines += ["```json", json.dumps(definition, indent=2), "```", ""]
        users = [
            o.operation_id for o in spec
            if o.body_ref and name in json.dumps(spec.resolve(o.body_ref, depth=2) or {})
        ]
        lines += [
            f"Referenced by {len(users)} operation(s)"
            + (f": {', '.join(users[:12])}" if users else "."),
            "",
        ]

    query_paged = [
        o.operation_id for o in spec
        if {"page", "size"} & set(o.query_params)
    ]
    lines += [
        "## Query-parameter pagination",
        "",
        f"{len(query_paged)} operations page via `page`/`size` query params instead:",
        "",
    ] + [f"- `{oid}`" for oid in sorted(query_paged)]

    pageable.write_text("\n".join(lines), encoding="utf-8")
    return [manifest, pageable]


def main() -> None:
    parser = argparse.ArgumentParser(description="Emit source-review artifacts")
    parser.add_argument("spec", nargs="?", default=os.environ.get("OPTIPLY_SPEC_PATH"))
    parser.add_argument("-d", "--outdir", default=".")
    args = parser.parse_args()
    if not args.spec:
        parser.error("Provide a spec path or set OPTIPLY_SPEC_PATH")
    for path in write_manifest(args.spec, Path(args.outdir)):
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()
