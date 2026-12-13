"""The full call signature of one operation, for Python callers.

    from optiply.describe import describe_operation
    describe_operation(client.spec, "SupplierService_findAll")

Path parameters (with canonical names), query parameters with their reviewed
contracts, form, header and fixed query parameters, the body fields the client
requires, wire semantics, the queryData paging contract and the body and
response schemas. Pure: it reads the bundled spec and makes no request. For an
approval prompt (risk, identifiers, required fields) use `OptiplyClient.effect`.
"""

from __future__ import annotations

from typing import Any

from . import params as param_map
from .spec import Spec


def describe_operation(spec: Spec, operation_id: str, schema_depth: int = 2) -> dict[str, Any]:
    op = spec.get(operation_id)
    if op is None:
        suggestions = [o.operation_id for o in spec.search(operation_id, limit=5)]
        raise KeyError(f"Unknown operation {operation_id!r}; did you mean: {', '.join(suggestions) or 'nothing close'}")
    result_note = param_map.NON_REST_NOTES.get("_concept_lines") if "concept" in op.path and "line" in op.path else None
    body_fields = spec.body_fields(op.body_ref)
    return {
        **op.brief(),
        **({"transport_warning": result_note} if result_note else {}),
        "path_parameters": op.path_param_hints(),
        "query_parameters": [
            {
                "name": p.name,
                "type": p.type,
                "required": p.required,
                "description": p.description,
                **({"contract": contract} if (contract := spec.contract_for(op.operation_id, p.name)) else {}),
            }
            for p in op.params
            if p.location == "query"
        ],
        "form_parameters": [{"name": p.name, "type": p.type, "required": p.required,
                             "description": p.description, "decoded_part_schema": spec.resolve(p.schema_ref, depth=schema_depth)}
                            for p in op.params if p.location == "formData"],
        "header_parameters": [{"name": p.name, "required": p.required}
                              for p in op.params if p.location == "header"],
        "fixed_query": dict(op.fixed_query),
        "body_fields": body_fields,
        "wire_semantics": param_map.body_contract(op.operation_id),
        "query_data_contract": param_map.query_data_contract(
            [f["name"] for fields in body_fields.values() for f in fields]
        ),
        "body_schema": spec.resolve(op.body_ref, depth=schema_depth),
        "response_schema": spec.resolve(op.response_ref, depth=1),
        "uses_default_webshop": op.needs_webshop,
        "admin_gated": op.operation_id in param_map.ADMIN_GATED,
    }
