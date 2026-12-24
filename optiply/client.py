"""Spec-driven transport for reviewed external operations.

call() handles request/response operations; stream() preserves SSE event delivery.
Configured-but-unresolved resources remain visible, not silently callable.
"""

from __future__ import annotations

import json
import math
import os
import re
import base64
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, unquote, urlsplit

import httpx

from .auth import AuthError, BearerToken, Credentials, TokenManager

if TYPE_CHECKING:
    # Imported lazily below: optiply-agent vendors a fixed file list
    # (scripts/sync_sdk_vendor.py there) that has client.py but not login.py,
    # and always passes bearer_token, so it must never import login.py.
    from .login import UserLogin
from .environments import API_BASE_URLS, environment_for, operation_route, validate_token_environment
from . import params as param_map
from .spec import Operation, Spec, default_spec_path, load_spec

DEFAULT_BASE_URL = "https://api.optiply.com"

# Cap on serialized response size handed back to an agent. Responses off a
# 627-definition schema can be enormous; truncation keeps context usable.
DEFAULT_MAX_RESPONSE_CHARS = 60_000


# Room left in the budget for the `_truncated` marker itself.
_TRUNCATION_MARKER_RESERVE = 600

# Backend error messages regularly carry internals: Java exception and class
# names, SQL, stack frames (e.g. "Can't convert key of class java.util.UUID to
# class io.confluent.kafka.serializers.protobuf.KafkaProtobufSerializer",
# "IllegalArgumentException: Invalid UUID string"). A message matching any of
# these is withheld from `public_message`.
_INTERNAL_DETAIL_PATTERNS = (
    # Fully qualified class names: java.util.UUID, org.hibernate.X
    re.compile(r"\b(?:[a-z][a-z0-9_]*\.){2,}[A-Z]\w*"),
    # CamelCase exception/error class names: IllegalArgumentException
    re.compile(r"\b[A-Z][a-z]\w*(?:Exception|Error)\b"),
    # Stack frames: at com.x.Y.method(Y.java:12)
    re.compile(r"\(\w+\.(?:java|kt|go|py):\d+\)"),
    re.compile(
        r"\b(?:select\b.{0,300}?\bfrom|insert\s+into|delete\s+from|update\b.{0,100}?\bset)\b"
        r"|\bsql\s*state\b|\bsqlstate\b|\bjdbc\b|\bhibernate\b|\bsql\s+(?:error|exception|syntax)\b"
        r"|\bviolates\s+(?:foreign\s+key|unique|not-null|check)\b|\bduplicate\s+key\s+value\b"
        r"|\brelation\s+\"|\bstack\s*trace\b|\bnull\s*pointer\b|\bnil\s+pointer\b|\bpanic:",
        re.IGNORECASE | re.DOTALL,
    ),
)


def shows_internal_details(text: str) -> bool:
    """True when an error message exposes backend internals (class names,
    SQL, stack frames) that should never be shown to a person."""
    return any(p.search(text) for p in _INTERNAL_DETAIL_PATTERNS)


_SAME_AS_BODY = object()


class OptiplyError(RuntimeError):
    """`str(exc)` and `body` keep the backend's error verbatim, for code that
    classifies or logs failures. Anything shown to a person (an end user, an
    assistant's output) uses `public_message` and `public_body` instead, which leave
    out backend internals — see `shows_internal_details`. Both default to the
    raw values; only backend error responses (`_shape`) set them apart."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        body: Any = None,
        public_message: str | None = None,
        public_body: Any = _SAME_AS_BODY,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.body = body
        self.public_message = message if public_message is None else public_message
        self.public_body = body if public_body is _SAME_AS_BODY else public_body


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


class InvalidBody(OptiplyError):
    """Raised before sending when body values break the spec's own constraints:
    a deprecated field, a value outside an enum or a number outside its
    minimum/maximum.
    The API accepts several of these with a 200 and stores them (QA,
    2026-09-29: MOV -5, lead time -3, orderType "BOGUS" creating an empty
    draft; the flat promotion `increase`/`upliftType` answer 500
    "deprecated"). Promotion dates in the past are valid: the API's "must be
    greater than today" text is not enforced (live, 2026-12-04)."""


_SCALAR_TYPES = ("integer", "number", "boolean", "string")


def _definition(spec: Any, meta: dict[str, Any]) -> dict[str, Any] | None:
    ref = str(meta.get("$ref") or "")
    return (spec.definitions.get(ref.rsplit("/", 1)[-1]) or None) if ref else None


def _object_properties(spec: Any, meta: dict[str, Any]) -> dict[str, Any] | None:
    """Properties of an object schema, referenced or inline; None otherwise."""
    target = _definition(spec, meta) or meta
    props = target.get("properties")
    return props if isinstance(props, dict) else None


def _allowed_values(spec: Any, meta: dict[str, Any]) -> list[str] | None:
    for source in (meta, _definition(spec, meta) or {}):
        if isinstance(source.get("enum"), list):
            return [str(v) for v in source["enum"]]
    return None


def _hint(meta: dict[str, Any]) -> str:
    return f"{meta.get('title') or ''} {meta.get('description') or ''}".strip()


def _out_of_range(path: str, value: Any, meta: dict[str, Any]) -> list[str]:
    """The spec's `minimum`/`maximum` (swagger 2: `exclusiveMinimum` and
    `exclusiveMaximum` are flags on them) broken by `value`: Optiply's own
    allowed values, checked before sending."""
    if isinstance(value, str) and meta.get("type") in ("integer", "number"):
        # A JSON gateway accepts a quoted number for a numeric field: "0" is 0.
        try:
            value = float(value)
        except ValueError:
            return []
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return []
    if isinstance(value, float) and not math.isfinite(value):
        if meta.get("minimum") is not None or meta.get("maximum") is not None:
            return [f"{path}={value} is not a number within its range"]
        return []
    low, high = meta.get("minimum"), meta.get("maximum")
    if isinstance(low, (int, float)):
        if meta.get("exclusiveMinimum") is True and value <= low:
            return [f"{path}={value} must be above {low}"]
        if value < low:
            return [f"{path}={value} is below the minimum {low}"]
    if isinstance(high, (int, float)):
        if meta.get("exclusiveMaximum") is True and value >= high:
            return [f"{path}={value} must be below {high}"]
        if value > high:
            return [f"{path}={value} is above the maximum {high}"]
    return []


def _object_rules(spec: Any, meta: dict[str, Any]) -> list[Any]:
    """An object schema's `x-optiply-value-rules`: Optiply's rules that tie one
    field's allowed values to another field of the same object."""
    rules = (_definition(spec, meta) or meta).get("x-optiply-value-rules")
    return rules if isinstance(rules, list) else []


def _number(value: Any) -> float | None:
    """A sent number, a quoted number or a {"value": N} wrapper's number."""
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _rule_problems(rules: list[Any], body: dict[str, Any], prefix: str) -> list[str]:
    """Rules a field's own bound cannot say. `when` holds a field to a range
    only while a sibling has a given value (a RELATIVE promotion uplift is a
    percentage, -100 at least); a rule without the sibling sent does not apply.
    `together` fields are sent all at once and, with `sum`, add up to it (the
    A/B/C shares are percentages of one whole)."""
    problems: list[str] = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        together = rule.get("together")
        if isinstance(together, list) and together:
            sent = [name for name in together if body.get(name) is not None]
            if not sent:
                continue
            names = ", ".join(f"{prefix}{name}" for name in together)
            total = rule.get("sum")
            if len(sent) < len(together):
                needed = f", adding up to {total}" if total is not None else ""
                problems.append(f"{names} go together: send all {len(together)}{needed}")
                continue
            numbers = [n for n in (_number(body.get(name)) for name in together) if n is not None]
            if len(numbers) < len(together) or not all(math.isfinite(n) for n in numbers):
                problems.append(f"{names} must be numbers")
                continue
            added = sum(numbers)
            if (
                total is not None
                and len(numbers) == len(together)
                and abs(added - float(total)) > 1e-6
            ):
                problems.append(f"{names} add up to {added:g}; they must add up to {total}")
            continue
        field, when = rule.get("field"), rule.get("when")
        if not isinstance(field, str) or not isinstance(when, dict) or body.get(field) is None:
            continue
        if any(str(body.get(key)) != str(expected) for key, expected in when.items()):
            continue
        value = _number(body.get(field))
        condition = ", ".join(f"{key} {expected}" for key, expected in when.items())
        path = f"{prefix}{field}"
        if value is None:
            continue
        if not math.isfinite(value):
            problems.append(f"{path}={value} is not a number within its range with {condition}")
            continue
        shown = f"{value:g}"
        if "not" in rule and value == rule["not"]:
            problems.append(f"{path}={shown} is not allowed with {condition}")
            continue
        low, high = rule.get("minimum"), rule.get("maximum")
        if isinstance(low, (int, float)) and value < low:
            problems.append(f"{path}={shown} is below the minimum {low} with {condition}")
        elif isinstance(high, (int, float)) and value > high:
            problems.append(f"{path}={shown} is above the maximum {high} with {condition}")
    return problems


def _value_problems(
    spec: Any,
    properties: dict[str, Any],
    body: Any,
    prefix: str,
    depth: int = 0,
    rules: list[Any] | None = None,
) -> list[str]:
    if depth > 6 or not isinstance(body, dict):
        return []
    problems: list[str] = _rule_problems(rules or [], body, prefix)
    for name, value in body.items():
        meta = properties.get(name)
        if not isinstance(meta, dict) or value is None:
            continue
        path = f"{prefix}{name}"
        if meta.get("deprecated"):
            problems.append(f"{path} is deprecated and must not be sent: {_hint(meta)}")
            continue
        props = _object_properties(spec, meta)
        if props is not None and meta.get("type") != "array":
            # A nullable wrapper's bound sits on the property, next to its $ref;
            # its number's type is the wrapper's own `value`, so a quoted number
            # ({"value": "0"}, as the web app sends it) is checked as the number.
            inner = props.get("value") if isinstance(props.get("value"), dict) else {}
            bounded = {**meta, "type": inner.get("type")} if inner.get("type") else meta
            if isinstance(value, dict):
                if "value" in value:
                    problems += _out_of_range(f"{path}.value", value.get("value"), bounded)
                problems += _value_problems(
                    spec, props, value, f"{path}.", depth + 1, _object_rules(spec, meta)
                )
            else:
                # A bare number sent for a wrapper is still held to its range.
                problems += _out_of_range(path, value, bounded)
            continue
        scalar = meta.get("type")
        if scalar in _SCALAR_TYPES and isinstance(value, (dict, list)):
            # e.g. PromotionServiceV2_create's uplift.increase is a plain int32,
            # unlike the {"value": N} wrapper on update: the API answers an
            # opaque proto error (live sweep, 2026-09-29).
            kind = "an object" if isinstance(value, dict) else "a list"
            problems.append(f"{path} must be a plain {scalar} here, not {kind}")
            continue
        allowed = _allowed_values(spec, meta)
        if allowed and isinstance(value, str) and value not in allowed:
            problems.append(f"{path}={value!r} is not an allowed value ({', '.join(allowed)})")
        problems += _out_of_range(path, value, meta)
        items = meta.get("items") if meta.get("type") == "array" else None
        if isinstance(items, dict) and isinstance(value, list):
            item_props = _object_properties(spec, items)
            if item_props is not None:
                for index, item in enumerate(value):
                    problems += _value_problems(
                        spec, item_props, item, f"{path}[{index}].", depth + 1,
                        _object_rules(spec, items),
                    )
    return problems


def body_value_problems(spec: Any, op: Operation, body: Any) -> list[str]:
    """Why `body`'s values break `op`'s own schema, found without a request.
    Empty when sendable. Shared with consuming agents, which run it before
    asking a customer to approve a write, so both refuse the same calls."""
    body_ref = getattr(op, "body_ref", None)
    definitions = getattr(spec, "definitions", None)
    if not body_ref or not isinstance(definitions, dict) or not isinstance(body, dict):
        return []
    schema = definitions.get(body_ref) or {}
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    return _value_problems(spec, properties, body, "", rules=_object_rules(spec, schema))


def _requested_page(body: Any) -> tuple[int, int] | None:
    """(size, page index) of a queryData.page request, or None."""
    query = body.get("queryData") if isinstance(body, dict) else None
    page = query.get("page") if isinstance(query, dict) else None
    if not isinstance(page, dict):
        return None
    try:
        size, index = int(page.get("size")), int(page.get("from") or 0)
    except (TypeError, ValueError):
        return None
    return (size, index) if size > 0 and index >= 0 else None


@dataclass
class CallResult:
    operation_id: str
    status: int
    data: Any
    truncated: bool = False
    warning: str | None = None
    risk: str | None = None
    content_type: str | None = None
    sensitive: bool = False

    def __repr__(self):
        return f"CallResult(operation_id={self.operation_id!r}, status={self.status!r}, sensitive={self.sensitive!r})"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "operation_id": self.operation_id,
            "status": self.status,
            "data": ({"content_base64": base64.b64encode(self.data).decode("ascii"),
                      "content_type": self.content_type} if isinstance(self.data, bytes) else self.data),
        }
        if self.sensitive:
            out["data"] = {"redacted": True, "reason": "Credential/configuration-bearing response withheld from agent serialization"}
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
        strict_tenant: bool = True,
        timeout: float = 60.0,
        max_response_chars: int = DEFAULT_MAX_RESPONSE_CHARS,
        truncate_list_to: int | None = None,
        app_bearer_token: str | None = None,
        user_uuid: str | None = None,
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
                "base_url looks like the OAuth audience "
                "(e.g. https://api.optiply.com/internal), not the API host. "
                "Pass https://api.optiply.com or https://api-accept.optiply.com; '/internal' is never part "
                "of the request path; leaving it in makes every call 404 at "
                "the gateway with an empty body."
            )
        try:
            self._environment = environment_for(self.base_url)
        except ValueError as exc:
            raise OptiplyError(str(exc)) from None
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

        bearer_token = bearer_token or os.environ.get("OPTIPLY_BEARER_TOKEN")
        if bearer_token and credentials:
            raise OptiplyError(
                "Pass either bearer_token or credentials, not both — ambiguous which "
                "identity should authenticate this client."
            )
        # App-host access is explicit. Never forward an API service credential or
        # silently send an acceptance token to the production app host.
        app_bearer_token = app_bearer_token or os.environ.get("OPTIPLY_APP_BEARER_TOKEN")
        self._app_tokens = BearerToken(app_bearer_token) if app_bearer_token else None
        self.user_uuid = user_uuid or os.environ.get("OPTIPLY_USER_UUID")
        # Identity, in order: an explicit bearer token, service credentials,
        # then the person signed in with `optiply login` (OS credential store).
        self._tokens: "BearerToken | TokenManager | UserLogin"
        self._m2m_credentials = None
        self._http = httpx.Client(timeout=timeout)
        if bearer_token:
            self._tokens = BearerToken(bearer_token)
            self.auth_mode = "bearer_token"
        else:
            self._m2m_credentials = credentials or Credentials.from_env_optional()
            if self._m2m_credentials is not None:
                self._validate_environment()
                self._tokens = TokenManager(self._m2m_credentials, self._http)
                self.auth_mode = "service_credentials"
            else:
                try:
                    from .login import LOGIN_CLIENTS, UserLogin
                except ImportError:  # a vendored copy without login.py
                    raise AuthError("No Optiply credentials: set OPTIPLY_BEARER_TOKEN, or "
                                    "OPTIPLY_CLIENT_ID and OPTIPLY_CLIENT_SECRET.") from None
                user = UserLogin.from_store(self._environment, http=self._http)
                if user is None:
                    sign_in = ("sign in with `optiply login` (or `optiply login --device`), or "
                               if self._environment in LOGIN_CLIENTS else
                               f"signing in is not available for {self._environment}; ")
                    raise AuthError(
                        f"No Optiply credentials: {sign_in}set OPTIPLY_BEARER_TOKEN, or "
                        "OPTIPLY_CLIENT_ID and OPTIPLY_CLIENT_SECRET."
                    )
                self._validate_environment()
                self._tokens = user
                self.auth_mode = "user_sign_in"

    def _validate_environment(self):
        if self.base_url != API_BASE_URLS[self._environment]:
            raise OptiplyError("Create a new client with matching credentials to switch environments")
        if self._m2m_credentials is not None:
            try:
                validate_token_environment(self._environment, self._m2m_credentials.token_url)
            except ValueError as exc:
                raise OptiplyError(str(exc)) from None

    def _route(self, op):
        self._validate_environment()
        try:
            return operation_route(op, self._environment)
        except ValueError as exc:
            raise OptiplyError(str(exc)) from None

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
                f"bearer_token=... — this client authenticates via {self.auth_mode}."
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
        supplied = {}
        for key, value in (path_params or {}).items():
            normalized = key.lower().replace("_", "")
            if normalized in supplied and str(supplied[normalized]) != str(value):
                raise OptiplyError("Conflicting aliases for path parameter: " + key)
            supplied[normalized] = value
        params: dict[str, Any] = {}

        for name in op.path_params:
            entity = param_map.resolve(op.path, name)
            canonical = param_map.canonical_name(op.path, name)
            keys = {candidate.lower().replace("_", "") for candidate in (canonical,name)}
            if len({str(supplied[key]) for key in keys if key in supplied}) > 1:
                raise OptiplyError("Conflicting canonical and wire parameter aliases")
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

        origin, path = self._route(op)
        for name, value in params.items():
            path = path.replace("{" + name + "}", quote(str(value), safe=""))
        url = f"{origin}{path}"
        if httpx.URL(url).raw_path.split(b"?",1)[0] != path.encode("ascii"):
            raise OptiplyError("Path normalization would change the configured endpoint")
        return url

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
        normalized = {}
        for key,value in result.items():
            name=key.lower().replace("_", "")
            if name in normalized and str(result[normalized[name]]) != str(value):
                raise OptiplyError("Conflicting query parameter aliases")
            normalized[name]=key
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
        for name, value in op.fixed_query:
            equivalent_bool = isinstance(result.get(name),bool) and value in ("true","false") and str(result[name]).lower()==value
            if name in result and str(result[name]) != value and not equivalent_bool:
                raise OptiplyError("Configured query constant cannot be overridden: " + name)
            result[name] = value
        missing = [p.name for p in op.params if p.location == "query" and p.required and result.get(p.name) is None]
        if missing:
            raise OptiplyError("Missing required query parameter(s): " + ", ".join(missing))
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
        origin, path = self._route(op)
        return {
            "operation_id": op.operation_id,
            "risk": op.risk,
            "mutates_business_data": op.risk != "read",
            "verification": param_map.verification(operation_id),
            "side_effects": op.side_effects,
            "unresolved_because": param_map.audit_gap(operation_id),
            "method": op.method.upper(),
            "path": path,
            "origin": origin,
            "environment": self._environment,
            "response_mode": op.response_mode,
            "transport_blocker": op.transport_blocker,
            "mcp_blocker": op.mcp_blocker,
            "identifiers": op.path_param_hints(),
            "required_body_fields": fields["required"],
            "form_fields": [{"name":p.name,"type":p.type,"required":p.required} for p in op.params if p.location=="formData"],
            "exclusive_form_groups": self.spec.raw_operation(op).get("x-optiply-exclusive-form-groups",[]),
            "optional_body_fields": fields["optional"],
            "unclassified_body_fields": fields["unknown"],
            "legacy": op.brief().get("prefer_instead"),
            "wire_semantics": param_map.body_contract(operation_id),
            "query_data_contract": param_map.query_data_contract(
                [f["name"] for bucket in fields.values() for f in bucket]
            ),
        }

    def call_resource(self, resource: str, *, method: str | None = None, **kwargs) -> CallResult:
        """Dispatch a configured FE resource; never guess among multiple verbs."""
        try: entry = self.spec.resource(resource)
        except KeyError: raise OptiplyError("Resource is not in the production configuration") from None
        ops = [op for op in self.spec if resource in op.resources and
               (method is None or op.method == method.lower())]
        if not ops:
            raise OptiplyError("Configured resource has no reviewed contract for this method")
        if method is None and any(op.origin == 'https://api.optiply.com' for op in ops):
            raise OptiplyError("API resource aliases are URL bindings; specify method explicitly")
        if len(ops) != 1:
            raise OptiplyError("Resource has multiple methods; specify method explicitly")
        return self.call(ops[0].operation_id, **kwargs)

    def call(
        self,
        operation_id: str,
        path_params: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        body: Any = None,
        confirm: bool = False,
        dry_run: bool = False,
        files: dict[str, Any] | None = None,
    ) -> CallResult:
        op = self.spec.get(operation_id)
        if op is None:
            close = [o.operation_id for o in self.spec.search(operation_id, limit=5)]
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            raise OptiplyError(f"Unknown operation '{operation_id}'.{hint}")

        self._pending_warning = None
        if op.transport_blocker:
            # In particular, never echo credential-bearing query/body previews.
            raise OptiplyError(op.transport_blocker)
        if op.response_mode == "sse" and not dry_run:
            raise OptiplyError("Use stream() for this event-stream operation")

        # dry_run sends nothing, so it is allowed regardless of permissions —
        # previewing the exact request is how a user decides whether to approve it.
        if dry_run:
            url = self._build_url(op, path_params or {})
            query = self._build_query(op, query)
            self._check_tenant_consistency(op, url, query, body)
            return CallResult(
                operation_id=operation_id,
                status=0,
                data={
                    "dry_run": True,
                    "method": op.method.upper(),
                    "url": url,
                    "query": query or {},
                    "body": {"redacted":True} if op.mcp_blocker else body,
                    "file_fields": sorted(self._file_fields(files)),
                    "risk": op.risk,
                    "mutates": op.risk != "read",
                },
                warning=self._pending_warning,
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
        problems = body_value_problems(self.spec, op, body)
        if problems:
            raise InvalidBody(f"{op.operation_id} was not sent: " + "; ".join(problems) + ".")
        if param_map.verification(operation_id) == "live-broken":
            raise KnownBroken(
                f"{operation_id} is known broken: {param_map.audit_gap(operation_id)} "
                f"Call optiply_describe_effect for the source and date, or optiply_audit_status "
                f"for the full list."
            )
        url = self._build_url(op, path_params or {})
        query = self._build_query(op, query)
        self._check_transport(op, body, files)
        response = self._send(op, url, query, body, files=files) if files else self._send(op, url, query, body)

        # One retry on 401 in case the cached token expired mid-flight. A
        # TokenManager can mint a fresh one on the retry; a BearerToken
        # cannot, and immediately raises AuthError from within _send() when
        # asked for a token after invalidate(). Swallow that specific case
        # and keep the original response so the real 401 body (e.g. an
        # issuer/audience mismatch, not necessarily expiry) reaches the
        # caller via the normal error path below, instead of being replaced
        # by a generic "likely expired or revoked" message that discards it.
        if response.status_code == 401:
            tokens = self._tokens_for(op)
            tokens.invalidate()
            try:
                response = self._send(op, url, query, body, files=files) if files else self._send(op, url, query, body)
            except AuthError:
                # Only a BearerToken's refusal is swallowed. A sign-in or
                # service credential that cannot refresh says why (for a
                # sign-in: run `optiply login`), not a bare 401.
                if not isinstance(tokens, BearerToken):
                    raise

        result = self._shape(op, response, body)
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

    @staticmethod
    def _file_fields(files):
        return set(files) if isinstance(files, dict) else {key for key, _ in (files or [])}

    def _check_transport(self, op, body, files):
        if files and 'multipart/form-data' not in op.consumes:
            raise OptiplyError('This operation has no reviewed multipart contract')
        file_fields = self._file_fields(files)
        if any(param_map.resolve(op.path,name)=='webshop' for name in file_fields):
            raise TenantMismatch('Webshop identifiers must be explicit text fields, not file parts')
        fields = file_fields | (set(body) if isinstance(body,dict) else set())
        required = {p.name for p in op.params if p.location == 'formData' and p.required}
        if required - fields:
            raise OptiplyError('Missing multipart field(s): ' + ', '.join(sorted(required - fields)))
        contract = self.spec.raw_operation(op)
        groups = contract.get('x-optiply-exclusive-form-groups',[])
        if sum(bool(set(group) & fields) for group in groups) > 1:
            raise OptiplyError('Multipart input branches cannot be combined')
        required_files = {p.name for p in op.params if p.location == 'formData' and p.type == 'file' and p.required}
        if required_files - file_fields:
            raise OptiplyError('Missing multipart file field(s): ' + ', '.join(sorted(required_files - file_fields)))

    def stream(self, operation_id, path_params=None, query=None, body=None, files=None, confirm=False):
        """Yield SSE events without buffering indefinitely or replaying the request.

        The caller owns iteration/closing and customer approval. Event data is JSON
        when decodable, otherwise text; this does not guess product event semantics.
        """
        op = self.spec.get(operation_id)
        if op is None or op.response_mode != 'sse':
            raise OptiplyError('Operation is not a reviewed event stream')
        if op.transport_blocker:
            raise OptiplyError(op.transport_blocker)
        self._check_permission(op, confirm)
        self._check_body(op, body)
        problems = body_value_problems(self.spec, op, body)
        if problems:
            raise InvalidBody(f"{op.operation_id} was not sent: " + "; ".join(problems) + ".")
        self._check_transport(op, body, files)
        url = self._build_url(op, path_params or {})
        kwargs = self._request_kwargs(op, url, self._build_query(op, query), body, files)
        try:
            with self._http.stream(op.method.upper(), url, **kwargs) as response:
                if 300 <= response.status_code < 400:
                    raise OptiplyError("Redirect refused; credentials are bound to the reviewed origin", status=response.status_code)
                if response.status_code >= 400:
                    raise OptiplyError('Event-stream request failed', status=response.status_code)
                if not response.headers.get('content-type','').lower().startswith('text/event-stream'):
                    raise OptiplyError('Expected text/event-stream response; request was not retried')
                event, lines = None, []
                for line in response.iter_lines():
                    if line.startswith('event:'):
                        event = line[6:].lstrip()
                    elif line.startswith('data:'):
                        lines.append(line[5:].lstrip())
                    elif not line and lines:
                        text = '\n'.join(lines)
                        try: data = json.loads(text)
                        except ValueError: data = text
                        yield {'event':event or 'message','data':data}
                        event, lines = None, []
                if lines:
                    text = '\n'.join(lines)
                    try: data = json.loads(text)
                    except ValueError: data = text
                    yield {'event':event or 'message','data':data}
        except httpx.HTTPError as exc:
            raise OptiplyError('Stream interrupted; write outcome unknown. Do not blindly retry.',
                               body={'operation_id':operation_id,'outcome':'unknown','retry_safe':False}) from exc

    def _tokens_for(self, op: Operation) -> "BearerToken | TokenManager | UserLogin":
        if op.origin == "https://api.optiply.com":
            return self._tokens
        if op.origin == "https://app.optiply.com" and self._app_tokens is not None:
            return self._app_tokens
        # A person's own sign-in token is what the web app sends to both hosts;
        # a service credential or a pasted API token is still never forwarded.
        if op.origin == "https://app.optiply.com" and self.auth_mode == "user_sign_in":
            return self._tokens
        raise OptiplyError("App-host operations require an explicit app_bearer_token or `optiply login`; API credentials are never forwarded")

    def _path_values(self, op, url):
        _, path = self._route(op)
        names = re.findall(r'\{([^}]+)\}', path)
        pattern = re.sub(r'\\\{[^}]+\\\}', '([^/]+)', re.escape(path))
        match = re.fullmatch(pattern, urlsplit(url).path)
        return {name:unquote(value) for name,value in zip(names,match.groups())} if match else {}

    def _check_tenant_consistency(self, op, url, query, body):
        values = [v for k,v in self._path_values(op,url).items() if param_map.resolve(op.path,k)=='webshop']
        for fields in (query,body):
            if isinstance(fields,dict):
                values.extend(str(v) for k,v in fields.items() if k.lower().replace('_','')=='webshopuuid' and v is not None)
        if len(set(values)) > 1:
            raise TenantMismatch('Path, query and body must identify the same webshop')
        for value in values:
            self._resolve_tenant(op,value)

    def _request_kwargs(self, op, url, query, body, files=None):
        destination = urlsplit(url)
        origin = destination.scheme + '://' + destination.netloc
        expected_origin, expected_path = self._route(op)
        pattern = re.sub(r'\\\{[^}]+\\\}', '([^/]+)', re.escape(expected_path))
        if (origin != expected_origin or destination.query or destination.fragment or
                not re.fullmatch(pattern, destination.path)):
            raise OptiplyError('Request origin is not approved for this credential')
        self._check_tenant_consistency(op,url,query,body)
        headers = {
            "Authorization": f"Bearer {self._tokens_for(op).token()}",
            "Accept": ', '.join(op.produces) if op.produces else "application/json",
        }
        declared_headers = {p.name for p in op.params if p.location == 'header'}
        if 'X-User-UUID' in declared_headers:
            if not self.user_uuid:
                raise OptiplyError('This operation requires an explicit user_uuid')
            headers['X-User-UUID'] = self.user_uuid
        if 'X-Webshop-UUID' in declared_headers:
            values = self._path_values(op, url)
            tenants = [value for name,value in values.items() if name.lower().replace('_','') == 'webshopuuid']
            if not tenants or len(set(tenants)) != 1:
                raise OptiplyError('Cannot bind tenant header to the request path')
            headers['X-Webshop-UUID'] = tenants[0]
        kwargs: dict[str, Any] = {'headers': headers, 'follow_redirects': False}
        if query:
            kwargs['params'] = {k:v for k,v in query.items() if v is not None}
        multipart = bool(files) or op.consumes == ('multipart/form-data',)
        if multipart:
            if body is not None and not isinstance(body, dict):
                raise OptiplyError('Multipart text fields must be a mapping')
            parts = list(files.items()) if isinstance(files,dict) else list(files or [])
            for key,value in (body or {}).items():
                if not isinstance(value,(str,int,float,bool)):
                    raise OptiplyError('Serialize multipart text values explicitly, including JSON parts')
                parts.append((key,(None,str(value))))
            if not parts:
                raise OptiplyError('This operation requires multipart form data')
            kwargs['files'] = parts  # httpx owns the boundary, including text-only forms
        elif body is not None and op.method in ('post','put','patch','delete'):
            kwargs['json'] = body
            headers['Content-Type'] = 'application/json'
        return kwargs

    def _send(self, op: Operation, url: str, query: dict[str, Any] | None, body: Any,
              files: dict[str, Any] | None = None) -> httpx.Response:
        kwargs = self._request_kwargs(op, url, query, body, files)
        try:
            response = self._http.request(op.method.upper(), url, **kwargs)
            if 300 <= response.status_code < 400:
                raise OptiplyError("Redirect refused; credentials are bound to the reviewed origin", status=response.status_code)
            return response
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

    def _shape(self, op: Operation, response: httpx.Response, body: Any = None) -> CallResult:
        sensitive = bool(self.spec.raw_operation(op).get("x-optiply-sensitive-result"))
        try:
            data: Any = response.json()
        except ValueError:
            data = response.text

        if response.status_code >= 400:
            if sensitive:
                raise OptiplyError("Sensitive integration request failed; response body withheld", status=response.status_code)
            status = response.status_code
            withheld = self._message_withheld(status, data)
            raise OptiplyError(
                self._describe_error(op, status, data),
                status=status,
                body=data,
                public_message=self._describe_error(op, status, data, public=True),
                public_body=None if withheld or status >= 500 else data,
            )

        if op.response_mode == "binary":
            if len(response.content) > self.max_response_chars:
                raise OptiplyError("Binary response exceeds configured response limit; increase max_response_chars explicitly")
            return CallResult(op.operation_id, response.status_code, response.content,
                              content_type=response.headers.get("content-type"), sensitive=sensitive)

        truncated = False
        serialized = json.dumps(data, default=str)
        if len(serialized) > self.max_response_chars:
            truncated = True
            data = self._truncate(data, serialized, _requested_page(body))

        return CallResult(op.operation_id, response.status_code, data, truncated, sensitive=sensitive)

    @staticmethod
    def _message_withheld(status: int, data: Any) -> bool:
        message = data.get("message") if isinstance(data, dict) else data
        return isinstance(message, str) and shows_internal_details(message)

    @classmethod
    def _describe_error(cls, op: Operation, status: int, data: Any, public: bool = False) -> str:
        """Unpack a google.rpc.Status envelope into a one-line explanation.

        The gateway returns {code, message, details:[ErrorInfo{reason, domain,
        metadata:{error_code, group, service}}]}. Surfacing `reason` and
        `error_code` beats handing an agent a raw envelope to parse.

        `public=True` builds the version safe to show a person: a message that
        exposes backend internals is replaced by a generic line, and the
        internal service name is left out of server errors. `reason` and
        `error_code` stay — they are stable codes, not internals.
        """
        base = f"{op.operation_id} returned {status}"
        if not isinstance(data, dict):
            if public and status >= 500:
                return f"{base}: internal server error"
            return base
        parts = []
        if data.get("message"):
            if public and cls._message_withheld(status, data):
                parts.append("internal server error (backend details withheld)")
            else:
                parts.append(str(data["message"]))
        for detail in data.get("details") or []:
            if not isinstance(detail, dict):
                continue
            reason = detail.get("reason")
            meta = detail.get("metadata") or {}
            code = meta.get("error_code")
            if reason:
                parts.append(f"{reason}" + (f" [{code}]" if code else ""))
            if meta.get("service") and not (public and status >= 500):
                parts.append(f"service={meta['service']}")
        return f"{base}: " + " | ".join(dict.fromkeys(parts)) if parts else base

    def _truncate(
        self, data: Any, serialized: str, page: tuple[int, int] | None = None
    ) -> Any:
        """Trim a long list rather than slicing the JSON in half.

        Keeps as many items as fit in max_response_chars. It used to keep a
        fixed 25, so a request for 200 supplier products came back with 25
        even when far more would have fit, and the page size the caller asked
        for looked ignored. `truncate_list_to`, when set, still caps the count.

        For a paged request (`page` = requested size and page index) the kept
        count is aligned so the returned rows are exactly one page of a
        smaller size, `meta.page` is rewritten to that size, and the marker
        names the next page. Otherwise a caller asking for page 2 at the size
        it requested skips every row that did not fit (QA, 2026-09-29: size
        200 returned 36 rows while meta.page.size still said 200).

        Always reports the ORIGINAL count. An earlier version returned the kept
        items with no total, so a caller counting the list saw 5 and believed
        that was all there was.
        """
        budget = self.max_response_chars - _TRUNCATION_MARKER_RESERVE
        if isinstance(data, dict):
            lists = {k: v for k, v in data.items() if isinstance(v, list) and v}
            if lists:
                # Trim the list that takes the most room; the rest stays whole.
                key = max(lists, key=lambda k: len(json.dumps(lists[k], default=str)))
                value = lists[key]
                rest = {k: v for k, v in data.items() if k != key}
                kept = self._fit(value, budget - len(json.dumps(rest, default=str)) - len(key))
                if 0 < kept < len(value):
                    marker = self._truncation_marker(len(value), kept, field=key)
                    if page is not None:
                        kept, rest, marker = self._align_page(page, kept, rest, len(value), key)
                    return {**rest, key: value[:kept], "_truncated": marker}
        if isinstance(data, list):
            kept = self._fit(data, budget)
            if 0 < kept < len(data):
                return {
                    "items": data[:kept],
                    "_truncated": self._truncation_marker(len(data), kept),
                }
        return {"preview": serialized[: self.max_response_chars]}

    def _align_page(
        self, page: tuple[int, int], kept: int, rest: dict[str, Any], total: int, key: str
    ) -> tuple[int, dict[str, Any], dict[str, Any]]:
        """Shrink `kept` to a page size that divides the requested offset, so the
        rows returned are page `offset // kept` at size `kept` and the next page
        continues without a gap."""
        size, index = page
        offset = size * index
        kept = next(k for k in range(kept, 0, -1) if offset % k == 0)
        current = offset // kept
        meta = rest.get("meta")
        if isinstance(meta, dict) and isinstance(meta.get("page"), dict):
            meta_page = {**meta["page"], "size": kept}
            if "current" in meta_page:
                meta_page["current"] = str(current)
            rest = {**rest, "meta": {**meta, "page": meta_page}}
        marker = {
            "field": key,
            "total_items": total,
            "items_returned": kept,
            "requested_page": {"size": size, "from": str(index)},
            "effective_page": {"size": kept, "from": str(current)},
            "next_page": {"size": kept, "from": str(current + 1)},
            "note": (
                f"Only {kept} of the {size} rows requested fit the "
                f"{self.max_response_chars}-character limit, so this is page {current} at "
                f"size {kept} (meta.page is rewritten to match). Continue with queryData.page "
                f"= next_page; requesting from={index + 1} at size {size} would skip rows."
            ),
        }
        return kept, rest, marker

    def _fit(self, items: list[Any], budget: int) -> int:
        """How many leading items serialize within `budget` characters."""
        used = 2  # the list's brackets
        kept = 0
        for item in items:
            if self.truncate_list_to is not None and kept >= self.truncate_list_to:
                break
            used += len(json.dumps(item, default=str)) + 2  # ", " separator
            if used > budget:
                break
            kept += 1
        return kept

    def _truncation_marker(self, total: int, kept: int, field: str | None = None) -> dict[str, Any]:
        return {
            **({"field": field} if field else {}),
            "total_items": total,
            "items_returned": kept,
            "note": (
                f"The response exceeded the {self.max_response_chars}-character limit, so only "
                f"the first {kept} of {total} items are included. Request a page size of "
                f"{kept} or less and page through for the rest; do not treat the returned "
                "count as the total."
            ),
        }

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "OptiplyClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
