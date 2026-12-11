"""Customer sign-in: the same Optiply login page as the web app and the MCP.

`optiply login` signs a person in through login.optiply.com and keeps their
refresh token in the operating system's credential store (macOS Keychain,
Windows Credential Manager, Secret Service on Linux) via `keyring`. The SDK
then calls the API with that person's own token, so the backend applies their
own roles and webshop access, exactly as in the web app.

Two flows, both for public clients (no secret ships with the SDK):

* browser (default): authorization code with PKCE and a loopback redirect to
  127.0.0.1 (RFC 8252). The registered callback ports are fixed; the first
  free one is used.
* device code (`--device`, RFC 8628): for machines without a browser; the
  person confirms a short code on any other device.

The token is for the Optiply /internal API (the same audience the web app
uses), requested directly: there is no exchange step and no secret.
Access tokens live in memory only; only the refresh token and the signed-in
e-mail are stored. Tokens are never printed, logged or returned by tools.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import webbrowser
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from .auth import EXPIRY_SKEW_SECONDS, AuthError


@dataclass(frozen=True)
class LoginClient:
    """The Auth0 application customers sign in with, per environment."""

    domain: str
    client_id: str
    audience: str
    callback_ports: tuple[int, ...]

    @property
    def token_url(self) -> str:
        return f"{self.domain}/oauth/token"


# "Optiply SDK" in the production tenant: a first-party native app, public
# client (token endpoint auth "none"), grants authorization_code,
# refresh_token and device_code, rotating refresh tokens. Its callbacks are
# exactly http://127.0.0.1:<port>/callback for these ports.
LOGIN_CLIENTS = MappingProxyType({
    "production": LoginClient(
        domain="https://login.optiply.com",
        client_id="MTmFy3eMOHXVqaQkJnqfuMdj2AjPoPTQ",
        audience="https://api.optiply.com/internal",
        callback_ports=(8765, 8766, 8767),
    ),
})
SCOPE = "openid profile email offline_access"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
KEYRING_SERVICE = "optiply-sdk"


def _say(message: str) -> None:
    # Flushed at once: the sign-in prompt must reach a piped or captured
    # terminal while the command is still waiting for the person.
    print(message, flush=True)
LOGIN_TIMEOUT_SECONDS = 300


def login_client(environment: str) -> LoginClient:
    try:
        return LOGIN_CLIENTS[environment]
    except KeyError:
        raise AuthError(
            f"Signing in is available for {', '.join(LOGIN_CLIENTS)} only; "
            f"for {environment}, use OPTIPLY_BEARER_TOKEN or service credentials."
        ) from None


class TokenStore:
    """The refresh token and e-mail of the signed-in person, in the OS
    credential store. One entry per environment."""

    def _keyring(self):
        try:
            import keyring
            from keyring.errors import NoKeyringError
        except ImportError:  # pragma: no cover - keyring is a declared dependency
            raise AuthError("Signing in needs the 'keyring' package: pip install keyring") from None
        return keyring, NoKeyringError

    def load(self, environment: str) -> dict[str, Any] | None:
        keyring, no_keyring = self._keyring()
        try:
            raw = keyring.get_password(KEYRING_SERVICE, environment)
        except no_keyring:
            return None
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        return data if isinstance(data, dict) and data.get("refresh_token") else None

    def save(self, environment: str, data: dict[str, Any]) -> None:
        keyring, no_keyring = self._keyring()
        try:
            keyring.set_password(KEYRING_SERVICE, environment, json.dumps(data))
        except no_keyring:
            raise AuthError(
                "No OS credential store is available to keep your sign-in. On a server, "
                "set OPTIPLY_BEARER_TOKEN or use service credentials instead."
            ) from None

    def clear(self, environment: str) -> None:
        keyring, no_keyring = self._keyring()
        try:
            keyring.delete_password(KEYRING_SERVICE, environment)
        except Exception:  # absent entry or no store: nothing to clear
            pass


def _error_text(response: httpx.Response) -> tuple[str, str]:
    try:
        body = response.json()
    except ValueError:
        return "http_" + str(response.status_code), ""
    return str(body.get("error") or response.status_code), str(body.get("error_description") or "")


def _post_form(http: httpx.Client, url: str, form: dict[str, str]) -> httpx.Response:
    try:
        return http.post(url, data=form, headers={"Accept": "application/json"}, follow_redirects=False)
    except httpx.HTTPError:
        raise AuthError("Could not reach the Optiply login service") from None


def _userinfo_email(http: httpx.Client, client: LoginClient, access_token: str) -> str | None:
    try:
        response = http.get(f"{client.domain}/userinfo", headers={"Authorization": f"Bearer {access_token}"})
        return response.json().get("email") if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


class UserLogin:
    """Token provider for a signed-in person: same interface as TokenManager
    (token / invalidate). Refreshes the access token with the stored refresh
    token and saves the rotated refresh token Auth0 returns."""

    def __init__(self, environment: str, refresh_token: str, email: str | None = None,
                 store: TokenStore | None = None, http: httpx.Client | None = None) -> None:
        self.environment = environment
        self.email = email
        self._client = login_client(environment)
        self._refresh_token = refresh_token
        self._store = store or TokenStore()
        self._http = http or httpx.Client(timeout=30.0)
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at = 0.0

    @classmethod
    def from_store(cls, environment: str, store: TokenStore | None = None,
                   http: httpx.Client | None = None) -> "UserLogin | None":
        if environment not in LOGIN_CLIENTS:
            return None
        store = store or TokenStore()
        data = store.load(environment)
        if not data:
            return None
        return cls(environment, data["refresh_token"], data.get("email"), store, http)

    def __repr__(self) -> str:  # never leak a token into logs or tracebacks
        return f"UserLogin(environment={self.environment!r}, email={self.email!r})"

    def token(self, force_refresh: bool = False) -> str:
        with self._lock:
            if force_refresh or self._token is None or time.time() >= self._expires_at:
                self._refresh()
            assert self._token is not None
            return self._token

    def invalidate(self) -> None:
        with self._lock:
            self._token = None
            self._expires_at = 0.0

    def _refresh(self) -> None:
        response = _post_form(self._http, self._client.token_url, {
            "grant_type": "refresh_token",
            "client_id": self._client.client_id,
            "refresh_token": self._refresh_token,
        })
        if response.status_code != 200:
            error, _ = _error_text(response)
            if error in ("invalid_grant", "unauthorized_client", "access_denied"):
                self._store.clear(self.environment)
                raise AuthError("Your Optiply sign-in has expired or was revoked. Run `optiply login` again.")
            raise AuthError(f"Refreshing your Optiply sign-in failed ({error})")
        data = response.json()
        token = data.get("access_token")
        if not token:
            raise AuthError("Sign-in refresh returned no access token")
        self._token = token
        self._expires_at = time.time() + max(int(data.get("expires_in", 3600)) - EXPIRY_SKEW_SECONDS, 30)
        rotated = data.get("refresh_token")
        if rotated and rotated != self._refresh_token:
            self._refresh_token = rotated
            self._store.save(self.environment, {"refresh_token": rotated, "email": self.email})


def _finish(environment: str, client: LoginClient, data: dict[str, Any], http: httpx.Client,
            store: TokenStore) -> dict[str, Any]:
    refresh_token = data.get("refresh_token")
    access_token = data.get("access_token")
    if not refresh_token or not access_token:
        raise AuthError("The login service returned no refresh token; sign-in was not saved")
    email = _userinfo_email(http, client, access_token)
    store.save(environment, {"refresh_token": refresh_token, "email": email})
    return {"environment": environment, "email": email}


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class _CallbackServer(http.server.HTTPServer):
    result: dict[str, str] | None = None


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        parts = urlsplit(self.path)
        if parts.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        self.server.result = {key: values[0] for key, values in parse_qs(parts.query).items()}  # type: ignore[attr-defined]
        ok = "code" in self.server.result  # type: ignore[attr-defined]
        body = ("<h1>Signed in to Optiply</h1><p>You can close this window and return to your terminal.</p>" if ok
                else "<h1>Sign-in did not complete</h1><p>Return to your terminal for details.</p>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:  # keep the authorization code out of stderr
        return


def _bind_callback_server(ports: tuple[int, ...]) -> tuple[_CallbackServer, int]:
    for port in ports:
        try:
            return _CallbackServer(("127.0.0.1", port), _CallbackHandler), port
        except OSError:
            continue
    raise AuthError(
        f"Ports {', '.join(map(str, ports))} on 127.0.0.1 are all in use; free one, "
        "or sign in with `optiply login --device`."
    )


def login_browser(environment: str = "production", *, open_browser: Callable[[str], Any] = webbrowser.open,
                  echo: Callable[[str], Any] = _say, http: httpx.Client | None = None,
                  store: TokenStore | None = None, timeout: float = LOGIN_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Sign in through the browser (authorization code + PKCE, loopback redirect)."""
    client = login_client(environment)
    http = http or httpx.Client(timeout=30.0)
    store = store or TokenStore()
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(32)
    server, port = _bind_callback_server(client.callback_ports)
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    url = f"{client.domain}/authorize?" + urlencode({
        "response_type": "code",
        "client_id": client.client_id,
        "redirect_uri": redirect_uri,
        "audience": client.audience,
        "scope": SCOPE,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    })
    echo(f"Opening your browser to sign in to Optiply. If it does not open, visit:\n{url}")
    try:
        open_browser(url)
        server.timeout = 1
        deadline = time.monotonic() + timeout
        while server.result is None and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    result = server.result
    if result is None:
        raise AuthError("Sign-in timed out; run `optiply login` again")
    if result.get("state") != state:
        raise AuthError("Sign-in response did not match this request (state mismatch); run `optiply login` again")
    if "error" in result:
        raise AuthError(f"Sign-in failed: {result.get('error_description') or result['error']}")
    if "code" not in result:
        raise AuthError("Sign-in returned no authorization code")
    response = _post_form(http, client.token_url, {
        "grant_type": "authorization_code",
        "client_id": client.client_id,
        "code": result["code"],
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
    })
    if response.status_code != 200:
        error, description = _error_text(response)
        raise AuthError(f"Sign-in failed: {description or error}")
    return _finish(environment, client, response.json(), http, store)


def login_device(environment: str = "production", *, echo: Callable[[str], Any] = _say,
                 sleep: Callable[[float], Any] = time.sleep, http: httpx.Client | None = None,
                 store: TokenStore | None = None) -> dict[str, Any]:
    """Sign in with a code confirmed on another device (device authorization grant)."""
    client = login_client(environment)
    http = http or httpx.Client(timeout=30.0)
    store = store or TokenStore()
    response = _post_form(http, f"{client.domain}/oauth/device/code", {
        "client_id": client.client_id, "audience": client.audience, "scope": SCOPE,
    })
    if response.status_code != 200:
        error, description = _error_text(response)
        raise AuthError(f"Could not start sign-in: {description or error}")
    device = response.json()
    echo(f"To sign in to Optiply, open {device['verification_uri_complete']}\n"
         f"and confirm the code {device['user_code']}. Waiting...")
    interval = float(device.get("interval", 5))
    deadline = time.monotonic() + float(device.get("expires_in", 900))
    while time.monotonic() < deadline:
        sleep(interval)
        response = _post_form(http, client.token_url, {
            "grant_type": DEVICE_GRANT, "client_id": client.client_id, "device_code": device["device_code"],
        })
        if response.status_code == 200:
            return _finish(environment, client, response.json(), http, store)
        error, description = _error_text(response)
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        if error == "expired_token":
            break
        raise AuthError(f"Sign-in failed: {description or error}")
    raise AuthError("The sign-in code expired; run `optiply login --device` again")


def logout(environment: str = "production", *, http: httpx.Client | None = None,
           store: TokenStore | None = None) -> bool:
    """Revoke the stored refresh token (best effort) and forget it."""
    client = login_client(environment)
    store = store or TokenStore()
    data = store.load(environment)
    if not data:
        return False
    try:
        (http or httpx.Client(timeout=30.0)).post(
            f"{client.domain}/oauth/revoke",
            json={"client_id": client.client_id, "token": data["refresh_token"]},
        )
    except httpx.HTTPError:
        pass  # forgetting it locally is what matters; the token also expires on its own
    store.clear(environment)
    return True


def status(environment: str = "production", *, store: TokenStore | None = None) -> dict[str, Any] | None:
    """Who is signed in, without any token."""
    data = (store or TokenStore()).load(environment) if environment in LOGIN_CLIENTS else None
    return {"environment": environment, "email": data.get("email")} if data else None
