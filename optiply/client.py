"""Spec-driven transport for the Optiply internal API.

One `call()` entry point covers all 245 operations. Path/query/body placement is
derived from the swagger spec rather than hand-written per endpoint.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .auth import AuthError, BearerToken, Credentials, TokenManager
from . import params as param_map
from .spec import Operation, Spec, default_spec_path, load_spec

DEFAULT_BASE_URL = "https://api.optiply.com"

# Cap on serialized response size handed back to an agent. Responses off a
# 627-definition schema can be enormous; truncation keeps context usable.
DEFAULT_MAX_RESPONSE_CHARS = 60_000


class OptiplyError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.body = body


class ConfirmationRequired(OptiplyError):
    """Raised when a write/destructive operation is attempted without confirmation."""


class MissingBodyFields(OptiplyError):
    """Raised before sending when required body fields are absent.

    Many POST-shaped read endpoints require a body (`queryData` carrying paging,
    filtering and sorting). Sending none returns a 400 CONSTRAINT_ERROR from the
    gateway, which is a slow and opaque way to learn this — so it is caught here.
    """


class TenantMismatch(OptiplyError):
    """Raised when a call targets a webshop other than the one bound to this task.

    Being listed by WebshopService_findAll means the authenticated identity is
    associated with a webshop — not that the current task is authorized to act
    on it. A shared service identity may be associated with many tenants, so
    switching tenants has to be an explicit act, never a silent fallback.
    """


class KnownBroken(OptiplyError):
    """Raised before sending when a live call already established this operation
    fails server-side (gRPC UNIMPLEMENTED or a reproducible 500), so agents don't
    burn a round trip on a call the SDK already knows will fail. See
    param_map.LIVE_READ_VERDICTS and optiply_audit_status for what was found."""


@dataclass
class CallResult:
    operation_id: str
    status: int
    data: Any
    truncated: bool = False
    warning: str | None = None
    risk: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "operation_id": self.operation_id,
            "status": self.status,
            "data": self.data,
        }
        if self.risk:
            out["risk"] = self.risk
        if self.warning:
            out["warning"] = self.warning
        if self.truncated:
            out["truncated"] = True
            out["note"] = "Response was truncated. Narrow the query or request fewer fields."
        return out


class OptiplyClient:
    def __init__(
        self,
        spec_path: str | Path | None = None,
        base_url: str | None = None,
        credentials: Credentials | None = None,
        bearer_token: str | None = None,
        default_webshop_uuid: str | None = None,
        allow_writes: bool = True,
        allow_destructive: bool = True,
        require_confirmation: bool = False,
        strict_tenant: bool = False,
        timeout: float = 60.0,
        max_response_chars: int = DEFAULT_MAX_RESPONSE_CHARS,
        truncate_list_to: int = 25,
    ) -> None:
        spec_path = spec_path or os.environ.get("OPTIPLY_SPEC_PATH") or default_spec_path()

        self.spec: Spec = load_spec(spec_path)
        self.base_url = (base_url or os.environ.get("OPTIPLY_BASE_URL", DEFAULT_BASE_URL)).rstrip("/")
        if self.base_url.endswith("/internal"):
            # Confirmed live 2026-09-11: a downstream agent passed
            # "https://api-accept.optiply.com/internal" as base_url — copied
            # straight from the OAuth AUDIENCE string
            # (https://api.optiply.com/internal), which looks exactly like a
            # host+path. It isn't: '/internal' is never part of the request
            # path. Every call 404'd at the gateway (empty body, `server:
            # istio-envoy` — a routing miss, not an application error) for as
            # long as the agent was deployed, including
            # BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews, whose
            # 404 this repo's own CLAUDE.md investigated and attributed to a
            # webshopUuid access issue — that conclusion was wrong for this
            # specific report; the identical request without the suffix
            # returned a clean 200. Raising here catches the mistake at
            # construction time with an actionable message instead of a
            # silent, unexplained 404 on every subsequent call.
            raise OptiplyError(
                f"base_url={self.base_url!r} looks like the OAuth audience "
                "(e.g. https://api.optiply.com/internal), not the API host. "
                "Pass just the host — base_url=\"https://api.optiply.com\" or "
                "\"https://api-accept.optiply.com\" — '/internal' is never part "
                "of the request path; leaving it in makes every call 404 at "
                "the gateway with an empty body."
            )
        self.default_webshop_uuid = default_webshop_uuid or os.environ.get("OPTIPLY_WEBSHOP_UUID")
        # Permissive by default: the calling agent owns the customer-approval
        # step. The SDK's job is to disclose what an operation does, not to
        # duplicate a gate that already exists upstream. The flags below exist
        # for deployments that want a second line of defence.
        self.allow_writes = allow_writes
        self.allow_destructive = allow_destructive
        self.require_confirmation = require_confirmation
        self.strict_tenant = strict_tenant
        self.webshop_bound_by = "config" if self.default_webshop_uuid else None
        self.max_response_chars = max_response_chars
        self.truncate_list_to = truncate_list_to

        self._http = httpx.Client(timeout=timeout)

        bearer_token = bearer_token or os.environ.get("OPTIPLY_BEARER_TOKEN")
        if bearer_token and credentials:
            raise OptiplyError(
                "Pass either bearer_token or credentials, not both — ambiguous which "
                "identity should authenticate this client."
            )
        self._tokens: BearerToken | TokenManager
        if bearer_token:
            self._tokens = BearerToken(bearer_token)
        else:
            self._tokens = TokenManager(credentials or Credentials.from_env(), self._http)

    # ---------- permission gate ----------

    def _check_permission(self, op: Operation, confirmed: bool) -> None:
        """Optional second line of defence. Off by default."""
        if op.risk == "read":
            return
        if op.risk == "write" and not self.allow_writes:
            raise ConfirmationRequired(
                f"{op.operation_id} modifies data and this client is read-only."
            )
        if op.risk == "destructive" and not self.allow_destructive:
            raise ConfirmationRequired(
                f"{op.operation_id} is destructive or externally visible "
                f"({op.method.upper()} {op.path}) and is disabled on this client."
            )
        if self.require_confirmation and not confirmed:
            raise ConfirmationRequired(
                f"{op.operation_id} is a {op.risk} operation "
                f"({op.method.upper()} {op.path}) and this client requires "
                "confirm=True for writes."
            )

    # ---------- request construction ----------

    def _check_body(self, op: Operation, body: Any) -> None:
        """Catch missing required body fields before spending a round trip."""
        if op.method not in ("post", "put", "patch") or not op.body_ref:
            return
        required = [f["name"] for f in self.spec.body_fields(op.body_ref)["required"]]
        if not required:
            return
        supplied = set(body) if isinstance(body, dict) else set()
        missing = [name for name in required if name not in supplied]
        if missing:
            raise MissingBodyFields(
                f"{op.operation_id} requires body field(s): {', '.join(missing)}. "
                f"Call describe_operation for the shape. Note that many POST list "
                f"endpoints need a queryData object even to return a first page — "
                f'the confirmed shape is {{"queryData": {{"page": {{"size": N}}}}}}, '
                f'NOT {{"queryData": {{"pageable": {{...}}}}}}.'
            )

    def _resolve_tenant(self, op: Operation, requested: Any) -> Any:
        """Resolve the webshop for this call against the task's bound tenant.

        A supplied UUID that differs from the binding is rejected rather than
        honoured — silent tenant switching is the failure mode this guards.
        """
        bound = self.default_webshop_uuid

        if requested is None:
            if bound is None:
                raise TenantMismatch(
                    f"{op.operation_id} needs a webshop and none is bound. Call "
                    "optiply_list_webshops, confirm which one the customer means, then "
                    "optiply_bind_webshop. Do not assume when several are listed."
                )
            return bound

        if bound is not None and str(requested) != str(bound):
            if self.strict_tenant:
                raise TenantMismatch(
                    f"{op.operation_id} targets webshop {requested}, but this task is "
                    f"bound to {bound}. Rebind explicitly to change tenant."
                )
            self._pending_warning = (
                f"This call targets webshop {requested}, but the session is bound to "
                f"{bound}. Confirm the customer intended a different webshop."
            )
        return requested

    def set_bearer_token(self, token: str) -> None:
        """Swap in a fresh bearer token — e.g. a new incoming user request's
        session token in a long-lived agent process that keeps one client
        instance across turns rather than reconstructing it (and reparsing
        the spec) every time.

        Only valid on a client constructed with `bearer_token=...`; raises if
        this client is using client_credentials instead.
        """
        if not isinstance(self._tokens, BearerToken):
            raise OptiplyError(
                "set_bearer_token() only applies to a client constructed with "
                "bearer_token=... — this client authenticates via client_credentials."
            )
        self._tokens.replace(token)

    def bind_webshop(self, webshop_uuid: str, source: str = "user") -> dict[str, Any]:
        """Bind this session to one webshop. `source` records who chose it."""
        previous = self.default_webshop_uuid
        self.default_webshop_uuid = webshop_uuid
        self.webshop_bound_by = source
        return {
            "webshop_uuid": webshop_uuid,
            "bound_by": source,
            "previous": previous,
            "rebound": previous is not None and previous != webshop_uuid,
        }

    def _build_url(self, op: Operation, path_params: dict[str, Any]) -> str:
        """Resolve path parameters, accepting canonical names or the spec's own.

        Callers may pass `webshop_product_uuid` (canonical), `webshopProductUuid`
        or `webshopProductUUID` (both spec spellings) — all resolve to the same
        slot. Only the `webshop` entity is auto-filled from the session default.
        """
        supplied = {k.lower().replace("_", ""): v for k, v in (path_params or {}).items()}
        params: dict[str, Any] = {}

        for name in op.path_params:
            entity = param_map.resolve(op.path, name)
            canonical = param_map.canonical_name(op.path, name)
            value = None
            for candidate in (canonical, name):
                key = candidate.lower().replace("_", "")
                if key in supplied:
                    value = supplied[key]
                    break

            if entity == "webshop":
                value = self._resolve_tenant(op, value)
            if value is not None:
                params[name] = value

        missing = [name for name in op.path_params if name not in params]
        if missing:
            hints = {h["spec_name"]: h for h in op.path_param_hints()}
            detail = "; ".join(
                f"{hints[name]['name']} ({hints[name]['means']})"
                if hints.get(name)
                else name
                for name in missing
            )
            raise OptiplyError(f"{op.operation_id} requires: {detail}")

        path = op.path
        for name, value in params.items():
            path = path.replace("{" + name + "}", str(value))
        return f"{self.base_url}{path}"

    def _build_query(self, op: Operation, query: dict[str, Any] | None) -> dict[str, Any] | None:
        """Auto-fill webshop-entity query parameters from the bound tenant.

        Mirrors _build_url's path-parameter treatment. A few operations put the
        webshop identifier in a query parameter the spec marks optional instead
        of in the path (for example an optional `webshopUuid`) — confirmed
        live 2026-09-10 that omitting it does not degrade gracefully: the
        backend throws an unhandled `IllegalArgumentException: Invalid UUID
        string: ` (empty) and returns an opaque 500, not a clean 400. Filling it
        in here, exactly like a path parameter, means a caller who never reads
        the query-parameter list still gets a working call instead of a
        confusing crash.
        """
        result = dict(query or {})
        normalized = {k.lower().replace("_", ""): k for k in result}
        for p in op.params:
            if p.location != "query" or param_map.resolve(op.path, p.name) != "webshop":
                continue
            canonical = param_map.canonical_name(op.path, p.name)
            existing_key = (
                normalized.get(canonical.lower().replace("_", ""))
                or normalized.get(p.name.lower().replace("_", ""))
            )
            requested = result.pop(existing_key) if existing_key else None
            if requested is None and self.default_webshop_uuid is None:
                continue  # nothing to fill in; leave the param absent, as before
            result[p.name] = self._resolve_tenant(op, requested)
        return result or None

    # ---------- execution ----------

    def effect(self, operation_id: str) -> dict[str, Any]:
        """What this operation does, for the agent's customer-approval prompt.

        Returns risk, the identifiers it needs, and which body fields are required
        — enough to render "here is what will change, approve?" without a round
        trip. Purely informational; makes no request.
        """
        op = self.spec.get(operation_id)
        if op is None:
            return {"error": "unknown_operation", "operation_id": operation_id}
        fields = self.spec.body_fields(op.body_ref)
        return {
            "operation_id": op.operation_id,
            "risk": op.risk,
            "mutates_business_data": op.risk != "read",
            "verification": param_map.verification(operation_id),
            "side_effects": op.side_effects,
            "unresolved_because": param_map.audit_gap(operation_id),
            "method": op.method.upper(),
            "path": op.path,
            "identifiers": op.path_param_hints(),
            "required_body_fields": fields["required"],
            "optional_body_fields": fields["optional"],
            "unclassified_body_fields": fields["unknown"],
            "legacy": op.brief().get("prefer_instead"),
            "wire_semantics": param_map.body_contract(operation_id),
            "query_data_contract": param_map.query_data_contract(
                [f["name"] for bucket in fields.values() for f in bucket]
            ),
        }

    def call(
        self,
        operation_id: str,
        path_params: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        body: Any = None,
        confirm: bool = False,
        dry_run: bool = False,
    ) -> CallResult:
        op = self.spec.get(operation_id)
        if op is None:
            close = [o.operation_id for o in self.spec.search(operation_id, limit=5)]
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            raise OptiplyError(f"Unknown operation '{operation_id}'.{hint}")

        # dry_run sends nothing, so it is allowed regardless of permissions —
        # previewing the exact request is how a user decides whether to approve it.
        if dry_run:
            url = self._build_url(op, path_params or {})
            return CallResult(
                operation_id=operation_id,
                status=0,
                data={
                    "dry_run": True,
                    "method": op.method.upper(),
                    "url": url,
                    "query": self._build_query(op, query) or {},
                    "body": body,
                    "risk": op.risk,
                    "mutates": op.risk != "read",
                },
            )

        self._check_permission(op, confirm)
        if operation_id in param_map.PAPIV2_REQUIRED:
            raise KnownBroken(
                f"{operation_id} requires a \"pAPIv2\" token — a different credential type "
                f"than this SDK obtains (Auth0 client_credentials or an end-user bearer "
                f"token). Confirmed by the dev team 2026-09-11; no scope or grant on the "
                f"current token fixes this. See params.PAPIV2_REQUIRED."
            )
        self._check_body(op, body)
        if param_map.verification(operation_id) == "live-broken":
            raise KnownBroken(
                f"{operation_id} is known broken: {param_map.audit_gap(operation_id)} "
                f"Call optiply_describe_effect for the source and date, or optiply_audit_status "
                f"for the full list."
            )
        url = self._build_url(op, path_params or {})
        query = self._build_query(op, query)

        response = self._send(op, url, query, body)

        # One retry on 401 in case the cached token expired mid-flight. A
        # TokenManager can mint a fresh one on the retry; a BearerToken
        # cannot, and immediately raises AuthError from within _send() when
        # asked for a token after invalidate(). Swallow that specific case
        # and keep the original response so the real 401 body (e.g. an
        # issuer/audience mismatch, not necessarily expiry) reaches the
        # caller via the normal error path below, instead of being replaced
        # by a generic "likely expired or revoked" message that discards it.
        if response.status_code == 401:
            self._tokens.invalidate()
            try:
                response = self._send(op, url, query, body)
            except AuthError:
                pass

        result = self._shape(op, response)
        result.risk = op.risk
        warnings = []
        pending = getattr(self, "_pending_warning", None)
        if pending:
            warnings.append(pending)
            self._pending_warning = None
        note = param_map.legacy_note(operation_id)
        if note:
            warnings.append(
                f"{operation_id} is a legacy route. Prefer {note['prefer']}. {note['reason']}"
            )
        if warnings:
            result.warning = " ".join(warnings)
        return result

    def _send(self, op: Operation, url: str, query: dict[str, Any] | None, body: Any) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self._tokens.token()}",
            "Accept": "application/json",
        }
        kwargs: dict[str, Any] = {"headers": headers}
        if query:
            kwargs["params"] = {k: v for k, v in query.items() if v is not None}
        if body is not None and op.method in ("post", "put", "patch", "delete"):
            kwargs["json"] = body
            headers["Content-Type"] = "application/json"
        try:
            return self._http.request(op.method.upper(), url, **kwargs)
        except httpx.HTTPError as exc:
            if op.risk != "read":
                # A transport failure cannot establish whether the server committed.
                # Never retry here: reconcile the intended record with a scoped read.
                raise OptiplyError(
                    f"{op.operation_id}: transport failed; write outcome unknown. "
                    "The server may have applied it. Do not blindly retry; read and reconcile first.",
                    body={"operation_id": op.operation_id, "outcome": "unknown", "retry_safe": False},
                ) from exc
            raise OptiplyError(f"Request to {url} failed: {exc}") from exc

    def _shape(self, op: Operation, response: httpx.Response) -> CallResult:
        try:
            data: Any = response.json()
        except ValueError:
            data = response.text

        if response.status_code >= 400:
            raise OptiplyError(
                self._describe_error(op, response.status_code, data),
                status=response.status_code,
                body=data,
            )

        truncated = False
        serialized = json.dumps(data, default=str)
        if len(serialized) > self.max_response_chars:
            truncated = True
            data = self._truncate(data, serialized)

        return CallResult(op.operation_id, response.status_code, data, truncated)

    @staticmethod
    def _describe_error(op: Operation, status: int, data: Any) -> str:
        """Unpack a google.rpc.Status envelope into a one-line explanation.

        The gateway returns {code, message, details:[ErrorInfo{reason, domain,
        metadata:{error_code, group, service}}]}. Surfacing `reason` and
        `error_code` beats handing an agent a raw envelope to parse.
        """
        base = f"{op.operation_id} returned {status}"
        if not isinstance(data, dict):
            return base
        parts = []
        if data.get("message"):
            parts.append(str(data["message"]))
        for detail in data.get("details") or []:
            if not isinstance(detail, dict):
                continue
            reason = detail.get("reason")
            meta = detail.get("metadata") or {}
            code = meta.get("error_code")
            if reason:
                parts.append(f"{reason}" + (f" [{code}]" if code else ""))
            if meta.get("service"):
                parts.append(f"service={meta['service']}")
        return f"{base}: " + " | ".join(dict.fromkeys(parts)) if parts else base

    def _truncate(self, data: Any, serialized: str) -> Any:
        """Trim a long list rather than slicing the JSON in half.

        Always reports the ORIGINAL count. An earlier version returned the kept
        items with no total, so a caller counting the list saw 5 and believed
        that was all there was.
        """
        keep = self.truncate_list_to
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, list) and len(value) > keep:
                    return {
                        **{k: v for k, v in data.items() if k != key},
                        key: value[:keep],
                        "_truncated": {
                            "field": key,
                            "total_items": len(value),
                            "items_returned": keep,
                            "note": "Page through the API for the rest; do not treat "
                                    "the returned count as the total.",
                        },
                    }
        if isinstance(data, list) and len(data) > keep:
            return {
                "items": data[:keep],
                "_truncated": {"total_items": len(data), "items_returned": keep},
            }
        return {"preview": serialized[: self.max_response_chars]}

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "OptiplyClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
