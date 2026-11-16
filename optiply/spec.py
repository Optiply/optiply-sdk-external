"""Load the Optiply grpc-gateway Swagger 2.0 spec into a queryable operation registry.

The spec ships no `host`, `basePath`, `schemes` or `securityDefinitions`, so the
base URL and auth are supplied by the caller (see `optiply.client`).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, Literal

from .production_surface import path_items, EXCLUDED_RESOURCES

HTTP_METHODS = ("get", "post", "put", "patch", "delete")

# Raw gRPC routes that duplicate the REST gateway. Excluded from the registry.
GRPC_PATH_PREFIX = "/com.optiply."

Risk = Literal["read", "write", "destructive"]

# Leading verbs that read. Matched against the FIRST word of the operation name,
# never as substrings — substring matching classified `assignAccountRoles` and
# `associateAccounts` as reads, because "Account" contains "count".
_READ_VERBS = {
    "find", "get", "list", "search", "fetch", "read", "describe", "overview",
    "overviews", "count", "check", "validate", "preview", "download", "is", "has",
}

# Leading verbs for irreversible or externally-visible effects.
_DESTRUCTIVE_VERBS = {
    "delete", "remove", "revoke", "invalidate", "purge", "cancel", "disconnect",
    "unassociate", "detach",
}

# Paths that reach outside Optiply (mail to suppliers, billing portals, etc.).
_DESTRUCTIVE_PATHS = ("/email/send", "/portal-session", "/auth0/")


@dataclass(frozen=True)
class Param:
    name: str
    location: str  # path | query | body | header
    required: bool
    type: str | None = None
    description: str = ""
    schema_ref: str | None = None


@dataclass(frozen=True)
class Operation:
    operation_id: str
    service: str
    method: str
    path: str
    summary: str
    params: tuple[Param, ...]
    response_ref: str | None
    risk: Risk
    origin: str = "https://api.optiply.com"
    consumes: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    resources: tuple[str, ...] = ()
    fixed_query: tuple[tuple[str, str], ...] = ()
    response_mode: str = "json"
    transport_blocker: str | None = None
    mcp_blocker: str | None = None
    # Set only on search results: the request fields whose names matched the
    # query. Excluded from equality so a search hit still equals spec.get(id).
    matched_fields: tuple[str, ...] = field(default=(), compare=False)

    @property
    def path_params(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.params if p.location == "path")

    @property
    def query_params(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.params if p.location == "query")

    @property
    def body_ref(self) -> str | None:
        for p in self.params:
            if p.location == "body":
                return p.schema_ref
        return None

    @property
    def needs_webshop(self) -> bool:
        from . import params as _params

        return any(
            _params.resolve(self.path, name) == "webshop" for name in self.path_params
        )

    def path_param_hints(self) -> list[dict[str, Any]]:
        """Describe each path parameter and which entity's identifier it wants.

        45 routes take a bare `{uuid}` whose meaning changes per endpoint, and
        the path segment is sometimes misleading — `/account/v2/settings/{uuid}`
        wants an *account* UUID. Resolution comes from an explicit map, not from
        the shape of the path.
        """
        from . import params as _params

        hints = []
        for param in self.params:
            if param.location != "path":
                continue
            info = _params.describe(self.path, param.name)
            hints.append(
                {
                    "name": info["canonical"],
                    "spec_name": param.name,
                    "required": param.required,
                    "identifies": info["entity"],
                    "id_kind": info["id_kind"],
                    "means": info["means"] or param.description,
                }
            )
        return hints

    def canonical_path_params(self) -> dict[str, str]:
        """Canonical name -> the spelling this route actually uses."""
        from . import params as _params

        return {
            _params.canonical_name(self.path, name): name for name in self.path_params
        }

    def brief(self) -> dict[str, Any]:
        """Compact form for list/search results — keeps agent context small."""
        from . import params as _params

        out = {
            "operation_id": self.operation_id,
            "service": self.service,
            "method": self.method.upper(),
            "path": self.path,
            "origin": self.origin,
            "resources": list(self.resources),
            "consumes": list(self.consumes),
            "produces": list(self.produces),
            "response_mode": self.response_mode,
            "transport_blocker": self.transport_blocker,
            "mcp_blocker": self.mcp_blocker,
            "risk": self.risk,
            "verification": _params.verification(self.operation_id),
            "summary": self.summary,
        }
        if self.matched_fields:
            out["matched_fields"] = list(self.matched_fields)
        effects = _params.side_effects(self.operation_id)
        if effects:
            out["side_effects"] = effects
            out["pure_read"] = False
        gap = _params.audit_gap(self.operation_id)
        if gap:
            out["unresolved_because"] = gap
        note = _params.legacy_note(self.operation_id)
        if note:
            out["legacy"] = True
            out["prefer_instead"] = note["prefer"]
            out["why"] = note["reason"]
        stale = _params.deprioritized(self.operation_id)
        if stale:
            out["deprioritized"] = True
            out["why"] = (
                "No exact call site in the current frontend. "
                + (f"The app uses {stale['prefer']} instead. " if stale["prefer"] else "")
                + stale["note"]
            ).strip()
            if stale["prefer"]:
                out["prefer_instead"] = stale["prefer"]
        return out

    @property
    def side_effects(self) -> str | None:
        """Infrastructure state this operation writes despite changing no business data."""
        from . import params as _params

        return _params.side_effects(self.operation_id)

    @property
    def is_legacy(self) -> bool:
        from . import params as _params

        return (
            _params.legacy_note(self.operation_id) is not None
            or _params.deprioritized(self.operation_id) is not None
        )


def _words(operation_tail: str) -> list[str]:
    """Split an operation name into lowercase words on camelCase boundaries."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", operation_tail)
    return [w.lower() for w in re.split(r"[^A-Za-z0-9]+", spaced) if w]


def _classify(operation_id: str, method: str, path: str) -> Risk:
    from . import params as _params

    override = _params.RISK_OVERRIDES.get(operation_id)
    if override is not None:
        return override  # type: ignore[return-value]

    words = _words(operation_id.split("_", 1)[-1])
    first = words[0] if words else ""

    if any(frag in path for frag in _DESTRUCTIVE_PATHS):
        return "destructive"
    if method == "delete" or first in _DESTRUCTIVE_VERBS:
        return "destructive"
    if method == "get":
        return "read"
    if first in _READ_VERBS:
        return "read"
    return "write"


def _ref_name(node: Any) -> str | None:
    if isinstance(node, dict) and "$ref" in node:
        return node["$ref"].rsplit("/", 1)[-1]
    return None


class Spec:
    """Indexed view over the swagger document."""

    def __init__(self, document: dict[str, Any]) -> None:
        self.document = document
        self.definitions: dict[str, Any] = document.get("definitions", {})
        self.operations: dict[str, Operation] = {}
        self._raw_operations: dict[str, dict[str, Any]] = {}
        self.configured_resources: dict[str, dict[str, Any]] = {}
        self._by_service: dict[str, list[str]] = {}
        self._fields_cache: dict[str, tuple[str, ...]] = {}
        self._index()

    # ---------- construction ----------

    def _index(self) -> None:
        for path, methods in path_items(self.document):
            if path.startswith(GRPC_PATH_PREFIX):
                continue
            for method, op in methods.items():
                if method not in HTTP_METHODS:
                    continue
                operation_id = op.get("operationId")
                if not operation_id:
                    continue
                tags = op.get("tags") or ["Untagged"]
                params = tuple(
                    Param(
                        name=p.get("name", ""),
                        location=p.get("in", ""),
                        required=bool(p.get("required")),
                        type=p.get("type"),
                        description=(p.get("description") or "").strip(),
                        schema_ref=_ref_name(p.get("schema")) or _ref_name(p.get("x-optiply-part-schema")),
                    )
                    for p in op.get("parameters", [])
                )
                ok = (op.get("responses") or {}).get("200") or {}
                operation = Operation(
                    operation_id=operation_id,
                    service=tags[0],
                    method=method,
                    path=path,
                    summary=(op.get("summary") or op.get("description") or "").strip(),
                    params=params,
                    response_ref=_ref_name(ok.get("schema")),
                    risk=_classify(operation_id, method, path),
                    origin=op.get("x-optiply-origin", "https://api.optiply.com"),
                    consumes=tuple(op.get("consumes", ())),
                    produces=tuple(op.get("produces", ())),
                    resources=tuple(op.get("x-fe-resources", ())),
                    fixed_query=tuple(op.get("x-optiply-fixed-query", {}).items()),
                    response_mode=op.get("x-optiply-response-mode", "json"),
                    transport_blocker=op.get("x-optiply-transport-blocker"),
                    mcp_blocker=op.get("x-optiply-mcp-blocker"),
                )
                # Last path wins on a duplicate operationId (the raw export
                # keeps some operations at both a v1 and v2 path under the
                # same id). Build the service
                # index from the final, deduplicated self.operations rather
                # than appending per path seen, or a duplicate id populates
                # its (possibly stale) service group's list twice — inflating
                # optiply_list_services counts and duplicating rows in
                # optiply_list_operations even though self.operations itself
                # was never wrong.
                self.operations[operation_id] = operation
                self._raw_operations[operation_id] = op

        self._by_service = {}
        for operation_id, operation in self.operations.items():
            self._by_service.setdefault(operation.service, []).append(operation_id)

    # ---------- queries ----------

    def services(self) -> list[dict[str, Any]]:
        out = []
        for service, ids in sorted(self._by_service.items()):
            ops = [self.operations[i] for i in ids]
            out.append(
                {
                    "service": service,
                    "operations": len(ops),
                    "reads": sum(1 for o in ops if o.risk == "read"),
                    "writes": sum(1 for o in ops if o.risk != "read"),
                }
            )
        return out

    def by_service(self, service: str) -> list[Operation]:
        key = next(
            (s for s in self._by_service if s.lower() == service.lower()), None
        )
        if key is None:
            key = next(
                (s for s in self._by_service if service.lower() in s.lower()), None
            )
        if key is None:
            return []
        return [self.operations[i] for i in self._by_service[key]]

    def get(self, operation_id: str) -> Operation | None:
        return self.operations.get(operation_id)

    def raw_operation(self, op: Operation) -> dict[str, Any]:
        return self._raw_operations[op.operation_id]

    def resource(self, name: str) -> dict[str, Any]:
        """Account for configured-but-unresolved resources instead of hiding them."""
        if name not in self.configured_resources:
            raise KeyError(name)
        ops = [op for op in self if name in op.resources]
        return {**self.configured_resources[name], "excluded": name in EXCLUDED_RESOURCES,
                "operations": [op.brief() for op in ops],
                "contract_resolved": bool(ops),
                "transport_ready": bool(ops) and not any(op.transport_blocker for op in ops)}

    def search(self, query: str, limit: int = 25) -> list[Operation]:
        """Token-overlap search over operation id, path, service, summary and
        the names of the operation's request fields.

        Many capabilities exist only as a field on a generic update — a product's
        predecessor is `predecessorUuid` on `WebshopProductService_update`, which
        has no summary — so a search that cannot see field names reports such a
        capability as absent. camelCase in the query is split ("updateSupplier"
        finds SupplierService_update), and a trailing "s" is dropped so
        "predecessors" finds predecessorUuid. A term scores 2 in the operation
        id, 1.5 in a field name, 1 anywhere else, times its squared rarity
        across operations: "link" names 8-12 operations and "predecessor" 3, so
        without rarity "link predecessor" ranked every *LinkedSource op above
        the predecessor writes. Plain (unsquared) rarity left the two within
        0.01 of each other, and removing one *LinkedSource operation on
        2026-11-16 flipped the order; squaring makes the rarer term decide. A multi-word token that appears whole in the id or
        as a field name scores 2 more. Results reached through fields carry
        `matched_fields` so the caller sees why.
        """
        tokens = [t for t in re.split(r"[^A-Za-z0-9]+", query) if t]
        token_words = [
            [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _words(t)] for t in tokens
        ]
        terms = list(dict.fromkeys(w for words in token_words for w in words))
        if not terms:
            return []
        searchable = [
            (op, " ".join((op.operation_id, op.path, op.service, op.summary)).lower(), self._field_names(op))
            for op in self.operations.values()
        ]
        idf = {}
        for t in terms:
            hits = sum(t in base or any(t in name.lower() for name in fields) for _, base, fields in searchable)
            idf[t] = math.log(len(searchable) / hits) ** 2 if hits else 0.0
        scored: list[tuple[float, Operation]] = []
        for op, base, fields in searchable:
            op_id = op.operation_id.lower()
            # A field matches a token when it contains every word of it, so
            # "predecessorUuid" matches predecessorUuid but not supplierUuid.
            matched = tuple(
                name for name in fields
                if any(words and all(w in name.lower() for w in words) for words in token_words)
            )
            field_text = " ".join(matched).lower()
            score = sum(
                idf[t] * (2 if t in op_id else 1.5 if t in field_text else 1)
                for t in terms if t in base or t in field_text
            )
            for token, words in zip(tokens, token_words):
                whole = "".join(words)
                if len(words) > 1 and (
                    whole in op_id or any(name.lower().rsplit(".", 1)[-1] == whole for name in matched)
                ):
                    score += 2
            if score:
                # Only the fields that found a term nothing else did — listing
                # every supplierUuid on a "supplier" search would be noise.
                only_in_fields = [t for t in terms if t not in base]
                via_fields = tuple(
                    name for name in matched if any(t in name.lower() for t in only_in_fields)
                )
                scored.append((score, replace(op, matched_fields=via_fields) if via_fields else op))
        scored.sort(key=lambda pair: (-pair[0], pair[1].is_legacy, pair[1].operation_id))
        return [op for _, op in scored[:limit]]

    def _field_names(self, op: Operation) -> tuple[str, ...]:
        """Query parameter and request-body field names, nested objects as
        dotted paths. Nullable wrappers (`{"value": ...}`) are leaves: their
        inner `value`/`null` say nothing about the capability."""
        cached = self._fields_cache.get(op.operation_id)
        if cached is not None:
            return cached
        names: list[str] = [p.name for p in op.params if p.location == "query"]

        def walk(definition: str | None, prefix: str, depth: int, seen: frozenset[str]) -> None:
            schema = self.definitions.get(definition or "") or {}
            for name, meta in (schema.get("properties") or {}).items():
                path = f"{prefix}{name}"
                names.append(path)
                if not isinstance(meta, dict) or depth <= 0:
                    continue
                ref = _ref_name(meta) or _ref_name(meta.get("items"))
                if ref and "Nullable" not in ref and ref not in seen:
                    walk(ref, f"{path}.", depth - 1, seen | {ref})

        if op.body_ref:
            walk(op.body_ref, "", 2, frozenset({op.body_ref}))
        result = tuple(dict.fromkeys(names))
        self._fields_cache[op.operation_id] = result
        return result

    # ---------- schema resolution ----------

    def resolve(self, name: str | None, depth: int = 2) -> Any:
        """Expand a definition by name, following $refs to a bounded depth.

        Depth is bounded on purpose: the spec has 627 definitions and some are
        deeply recursive, so a full expansion would flood an agent's context.
        """
        if not name or name not in self.definitions:
            return None
        return self._expand(self.definitions[name], depth, set())

    @staticmethod
    def parse_param_contract(description: str) -> dict[str, Any] | None:
        """Recover an enum and default from a parameter's description prose.

        The export leaves most query params undocumented, but where the protobuf
        comment survived it states values in one of two shapes:
            "Possible values: A, B, C\nDefault: A"
            "Definition of filter by ['A', 'B']\nDefaults to 'A' if omitted"
        Parsing beats hand-coding: it keeps working when the spec is regenerated.
        """
        if not description:
            return None

        values: list[str] = []
        bracketed = re.search(r"\[([^\]]+)\]", description)
        if bracketed:
            values = re.findall(r"'([^']+)'|\"([^\"]+)\"", bracketed.group(1))
            values = [a or b for a, b in values]
        if not values:
            listed = re.search(r"Possible values?:\s*([^\n]+)", description, re.I)
            if listed:
                values = [v.strip() for v in listed.group(1).split(",") if v.strip()]

        default = None
        for pattern in (r"Defaults?\s+to\s+'([^']+)'", r"Default:\s*([^\n,]+)"):
            found = re.search(pattern, description, re.I)
            if found:
                default = found.group(1).strip()
                break

        if not values and default is None:
            return None
        contract: dict[str, Any] = {"source": "spec description"}
        if values:
            contract["values"] = values
        if default:
            contract["default"] = default
        return contract

    def contract_for(self, operation_id: str, param_name: str) -> dict[str, Any] | None:
        """Merge the spec-derived contract with any source-verified override."""
        from . import params as _params

        op = self.operations.get(operation_id)
        described = None
        if op:
            for param in op.params:
                if param.name == param_name and param.location == "query":
                    described = self.parse_param_contract(param.description)
                    break
        override = _params.param_contract(operation_id, param_name)
        if _params.deprioritized(operation_id) and param_name in ("filter", "sortBy", "order"):
            base = described or {}
            return {**base, "style": _params.LEGACY_LIST_CONTRACT, "source": "frontend catalog review"}
        if described and override:
            return {**described, **override}
        return override or described

    def body_fields(self, name: str | None) -> dict[str, list[dict[str, Any]]]:
        """Split a request body's top-level fields into required and optional.

        grpc-gateway emits no `required` array, but the protobuf comments survive
        as field descriptions prefixed ALWAYS / MANDATORY / OPTIONAL. That prose
        is the only requiredness signal the spec carries, so it is parsed here.
        """
        schema = self.definitions.get(name or "")
        if not schema:
            return {"required": [], "optional": [], "unknown": []}

        buckets: dict[str, list[dict[str, Any]]] = {"required": [], "optional": [], "unknown": []}
        for field, meta in (schema.get("properties") or {}).items():
            text = (meta.get("description") or meta.get("title") or "").strip()
            marker = re.match(r"\s*(ALWAYS|MANDATORY|REQUIRED|OPTIONAL)\b", text, re.I)
            bucket = "unknown"
            if field in schema.get("required", []):
                bucket = "required"
            elif marker:
                bucket = "optional" if marker.group(1).upper() == "OPTIONAL" else "required"
            buckets[bucket].append(
                {
                    "name": field,
                    "type": meta.get("type") or _ref_name(meta) or "object",
                    "description": re.sub(
                        r"^\s*(ALWAYS|MANDATORY|REQUIRED|OPTIONAL)\.?\s*", "", text, flags=re.I
                    )[:160],
                }
            )
        return buckets

    def _expand(self, node: Any, depth: int, seen: set[str]) -> Any:
        if isinstance(node, dict):
            ref = _ref_name(node)
            if ref:
                if depth <= 0 or ref in seen:
                    return {"$ref": ref}
                target = self.definitions.get(ref)
                if target is None:
                    return {"$ref": ref}
                return self._expand(target, depth - 1, seen | {ref})
            return {k: self._expand(v, depth, seen) for k, v in node.items()}
        if isinstance(node, list):
            return [self._expand(v, depth, seen) for v in node]
        return node

    def __iter__(self) -> Iterator[Operation]:
        return iter(self.operations.values())

    def __len__(self) -> int:
        return len(self.operations)


def default_spec_path() -> Path:
    """Use the wheel's bundled spec, or the repository spec for editable installs."""
    packaged = Path(__file__).with_name("api_swagger.json")
    return packaged if packaged.is_file() else Path(__file__).resolve().parents[1] / "api_swagger.json"


@lru_cache(maxsize=4)
def load_spec(path: str | Path) -> Spec:
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    # Reject arbitrary replacement specs; updating this boundary requires SDK review.
    import hashlib
    surface = json.loads(Path(__file__).with_name("external_surface.json").read_text())
    normalized = (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()
    if hashlib.sha256(normalized).hexdigest() != surface["spec_sha256"]:
        raise ValueError("Spec does not match this external SDK revision; install a reviewed SDK update")
    from .production_surface import compare
    production = json.loads(Path(__file__).with_name("production_surface.json").read_text())
    if not compare(production["routes"], document)["conforms_to_url_ceiling"]:
        raise ValueError("Spec exceeds the pinned production configuration URL ceiling")
    result = Spec(document)
    result.configured_resources = {row["resource"]: row for row in production["routes"]}
    return result
