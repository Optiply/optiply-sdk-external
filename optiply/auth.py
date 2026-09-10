"""Auth0 client-credentials token acquisition and caching."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

import httpx

DEFAULT_TOKEN_URL = "https://login.optiply.com/oauth/token"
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

    def __repr__(self) -> str:  # never leak the secret into logs or tracebacks
        return f"Credentials(client_id={self.client_id!r}, audience={self.audience!r})"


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
            )
        except httpx.HTTPError as exc:
            raise AuthError(f"Token request failed: {exc}") from exc

        if response.status_code != 200:
            # Auth0 error bodies are small and non-sensitive; surface them.
            raise AuthError(
                f"Token request returned {response.status_code}: {response.text[:300]}"
            )

        data = response.json()
        token = data.get("access_token")
        if not token:
            raise AuthError("Token response contained no access_token")

        self._token = token
        self._expires_at = time.time() + max(
            int(data.get("expires_in", 3600)) - EXPIRY_SKEW_SECONDS, 30
        )
