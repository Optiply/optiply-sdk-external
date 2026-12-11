"""Auth0 client-credentials token acquisition and caching."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

import httpx

DEFAULT_TOKEN_URL = "https://login.optiply.com/oauth/token"
# Exact endpoints, not an auth0.com suffix match or caller-supplied allowlist.
ALLOWED_TOKEN_URLS = frozenset({
    DEFAULT_TOKEN_URL,
    "https://optiply.eu.auth0.com/oauth/token",
    "https://optiply-staging.eu.auth0.com/oauth/token",
})
DEFAULT_AUDIENCE = "https://api.optiply.com/internal"

# Refresh this many seconds before nominal expiry, to absorb clock skew and
# in-flight request latency.
EXPIRY_SKEW_SECONDS = 60


class AuthError(RuntimeError):
    pass


@dataclass
class Credentials:
    client_id: str
    client_secret: str
    audience: str = DEFAULT_AUDIENCE
    token_url: str = DEFAULT_TOKEN_URL

    def __post_init__(self):
        self.validate_endpoint()

    def validate_endpoint(self):
        if self.token_url not in ALLOWED_TOKEN_URLS:
            raise AuthError("Token endpoint must be a reviewed HTTPS Optiply Auth0 endpoint")

    @classmethod
    def from_env(cls) -> "Credentials":
        """Read credentials from the environment.

        Secrets are never accepted as tool arguments — an agent should not be
        able to see, log, or exfiltrate them.
        """
        try:
            return cls(
                client_id=os.environ["OPTIPLY_CLIENT_ID"],
                client_secret=os.environ["OPTIPLY_CLIENT_SECRET"],
                audience=os.environ.get("OPTIPLY_AUDIENCE", DEFAULT_AUDIENCE),
                token_url=os.environ.get("OPTIPLY_TOKEN_URL", DEFAULT_TOKEN_URL),
            )
        except KeyError as exc:
            raise AuthError(
                f"Missing environment variable {exc.args[0]}. "
                "Set OPTIPLY_CLIENT_ID and OPTIPLY_CLIENT_SECRET."
            ) from exc

    @classmethod
    def from_env_optional(cls) -> "Credentials | None":
        """Service credentials from the environment, or None when neither
        variable is set (the client then looks for a stored sign-in). Exactly
        one of the two set is a configuration mistake and raises."""
        if not os.environ.get("OPTIPLY_CLIENT_ID") and not os.environ.get("OPTIPLY_CLIENT_SECRET"):
            return None
        return cls.from_env()

    def __repr__(self) -> str:  # never leak the secret into logs or tracebacks
        return f"Credentials(client_id={self.client_id!r}, audience={self.audience!r})"


class BearerToken:
    """Wraps a token supplied directly by the caller instead of one the SDK
    mints itself via client_credentials — e.g. the end user's own
    frontend-issued JWT, when the calling agent already receives it on every
    request it handles.

    Using the real user's own token means tenant isolation and permission
    scoping are enforced by the backend's own authorization for that exact
    user, rather than by this SDK's application-level webshop binding — a
    stronger boundary than a shared service credential that can see every
    tenant. `optiply_bind_webshop`/`--strict-tenant` remain useful for task
    scoping (one user can belong to more than one webshop), just not as the
    last line of defense against a credential reaching the wrong tenant.

    The SDK cannot refresh this token — it has no client_secret to do so.
    Whoever supplies it is responsible for keeping it current; call
    `replace()` with a fresh one (e.g. a newly issued session token) rather
    than expecting this object to reauthenticate on its own.
    """

    def __init__(self, token: str) -> None:
        self._token = token
        self._invalidated = False

    def token(self, force_refresh: bool = False) -> str:
        if self._invalidated:
            raise AuthError(
                "The supplied bearer token was rejected by the server (likely expired "
                "or revoked) and this SDK has no way to refresh a token it didn't mint "
                "itself. Obtain a fresh token from whatever issued this one, then call "
                "OptiplyClient.set_bearer_token(...) or construct a new client."
            )
        return self._token

    def invalidate(self) -> None:
        """Called on a 401 — marks the token as no longer usable. Does not
        attempt to refresh it; see `token()`."""
        self._invalidated = True

    def replace(self, token: str) -> None:
        """Swap in a fresh token — e.g. for a new incoming user request in a
        long-lived agent process that doesn't want to reconstruct the whole
        client (and reparse the spec) on every turn."""
        self._token = token
        self._invalidated = False


class TokenManager:
    """Fetches and caches a bearer token, refreshing shortly before expiry."""

    def __init__(self, credentials: Credentials, http: httpx.Client | None = None) -> None:
        self._credentials = credentials
        self._http = http or httpx.Client(timeout=30.0)
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at: float = 0.0

    def token(self, force_refresh: bool = False) -> str:
        with self._lock:
            if force_refresh or self._token is None or time.time() >= self._expires_at:
                self._fetch()
            assert self._token is not None
            return self._token

    def invalidate(self) -> None:
        """Drop the cached token. Called on a 401 so the next call re-authenticates."""
        with self._lock:
            self._token = None
            self._expires_at = 0.0

    def _fetch(self) -> None:
        self._credentials.validate_endpoint()
        payload = {
            "client_id": self._credentials.client_id,
            "client_secret": self._credentials.client_secret,
            "audience": self._credentials.audience,
            "grant_type": "client_credentials",
        }
        try:
            response = self._http.post(
                self._credentials.token_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            raise AuthError("Token request failed; credential details suppressed") from None

        if response.status_code != 200:
            # Auth0 error bodies are small and non-sensitive; surface them.
            raise AuthError(
                f"Token request returned {response.status_code}; response body suppressed"
            )

        data = response.json()
        token = data.get("access_token")
        if not token:
            raise AuthError("Token response contained no access_token")

        self._token = token
        self._expires_at = time.time() + max(
            int(data.get("expires_in", 3600)) - EXPIRY_SKEW_SECONDS, 30
        )
