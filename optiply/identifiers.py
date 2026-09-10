"""Generate IDENTIFIERS.md — the human-auditable identifier reference.

Run: python -m optiply.identifiers path/to/api_swagger.json [-o IDENTIFIERS.md]
"""

from __future__ import annotations

import argparse
import os
from collections import defaultdict

from . import params
from .spec import load_spec

TRAPS = [
    ("/api/account/v2/settings/{uuid}", "account_uuid", "path says `settings`"),
    ("/api/account/v2/settings/{uuid}/admin", "account_uuid", "path says `settings`"),
    ("/api/products/v3/{webshopUuid}/product/{uuid}", "webshop_product_uuid", "path says `product`"),
    ("/api/stock/v1/{webshopUuid}/webshop-product/{productUuid}/timeseries/history",
     "webshop_product_uuid", "param is named `productUuid`"),
    ("/api/supply/v1/supplier/product/{supplierProductId}", "supplier_product_id",
     "legacy handler taking a numeric int64 ID — prefer `SupplierProductService_updateUsingUUID`, "
     "which takes `supplier_product_uuid` and is what the frontend sends"),
    ("/api/promotion/v1/promotions/webshop-product/{uuid}", "webshop_product_uuid",
     "sibling routes use `{uuid}` for a promotion"),
]


def render(spec_path: str) -> str:
    spec = load_spec(spec_path)
    lines = [
        "# Identifier reference",
        "",
        "Which identifier every operation needs, in call order. Generated from the spec",
        "plus `optiply/params.py`; regenerate with `python -m optiply.identifiers`.",
        "",
        "The client accepts the canonical name, or either spelling the spec uses.",
        "",
        "## Entities",
        "",
        "| Canonical name | Kind | Means |",
        "|---|---|---|",
    ]
    for entity in params.ENTITIES.values():
        lines.append(f"| `{entity.key}` | {entity.id_kind} | {entity.label} |")

    lines += [
        "",
        "## Traps",
        "",
        "These routes name the parameter in a way that does not match what it wants:",
        "",
        "| Route | Actually wants | Why it misleads |",
        "|---|---|---|",
    ]
    for path, wants, why in TRAPS:
        lines.append(f"| `{path}` | `{wants}` | {why} |")

    by_service = defaultdict(list)
    for op in spec:
        by_service[op.service].append(op)

    lines += ["", "## Operations by service", ""]
    for service in sorted(by_service):
        lines += [f"### {service}", "", "| Operation | Method | Identifiers required |", "|---|---|---|"]
        for op in sorted(by_service[service], key=lambda o: o.operation_id):
            ids = ", ".join(f"`{h['name']}`" for h in op.path_param_hints()) or "—"
            lines.append(f"| `{op.operation_id}` | {op.method.upper()} | {ids} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the identifier reference")
    parser.add_argument("spec", nargs="?", default=os.environ.get("OPTIPLY_SPEC_PATH"))
    parser.add_argument("-o", "--output", default="IDENTIFIERS.md")
    args = parser.parse_args()
    if not args.spec:
        parser.error("Provide a spec path or set OPTIPLY_SPEC_PATH")
    with open(args.output, "w", encoding="utf-8") as handle:
        handle.write(render(args.spec))
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
