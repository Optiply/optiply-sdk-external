"""Customer sign-in: the same Optiply login page as the web app and the Optiply Agent connector.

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

Refresh tokens rotate, and Auth0 revokes the whole sign-in when a used one is
presented again. Several processes (two scripts, a notebook)
share one stored sign-in, so every refresh runs under a cross-process lock
(a lock file that holds no credential) and starts from the stored token.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import os
import secrets
import threading
import time
import webbrowser
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from .auth import EXPIRY_SKEW_SECONDS, AuthError

logger = logging.getLogger(__name__)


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
LOGIN_TIMEOUT_SECONDS = 300
DOCS_URL = "https://help.optiply.com/developers"


def _say(message: str) -> None:
    # Flushed at once: the sign-in prompt must reach a piped or captured
    # terminal while the command is still waiting for the person.
    print(message, flush=True)


def login_client(environment: str) -> LoginClient:
    try:
        return LOGIN_CLIENTS[environment]
    except KeyError:
        raise AuthError(
            f"Signing in is available for {', '.join(LOGIN_CLIENTS)} only; "
            f"for {environment}, use OPTIPLY_BEARER_TOKEN or service credentials."
        ) from None


# ── credential store ────────────────────────────────────────────────────────

class TokenStore:
    """The refresh token and e-mail of the signed-in person, in the OS
    credential store. One entry per environment."""

    def _keyring(self):
        try:
            import keyring
            from keyring.errors import KeyringError
        except ImportError:
            raise AuthError("Signing in needs the 'keyring' package: pip install keyring") from None
        return keyring, KeyringError

    def ensure_secure(self) -> None:
        """Refuse a store that is missing or keeps secrets in a plain file
        (keyring's fail/null backends, the keyrings.alt file backends): check
        before a sign-in, not after the person has completed it."""
        keyring, _ = self._keyring()
        backend = keyring.get_keyring()
        backends = getattr(backend, "backends", None)
        candidates = list(backends) if backends is not None else [backend]
        usable = [b for b in candidates
                  if not type(b).__module__.startswith(("keyring.backends.fail", "keyring.backends.null", "keyrings.alt"))]
        if not usable:
            raise AuthError(
                "No secure OS credential store is available to keep your sign-in "
                "(on a server, set OPTIPLY_BEARER_TOKEN or use service credentials instead)."
            )

    def load(self, environment: str) -> dict[str, Any] | None:
        keyring, keyring_error = self._keyring()
        try:
            raw = keyring.get_password(KEYRING_SERVICE, environment)
        except keyring_error as exc:
            raise AuthError(f"Could not read your Optiply sign-in from the OS credential store ({type(exc).__name__}); "
                            "unlock it, or set OPTIPLY_BEARER_TOKEN") from None
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        return data if isinstance(data, dict) and data.get("refresh_token") else None

    def exists(self, environment: str) -> bool:
        """True when an entry is stored, even an unreadable one."""
        keyring, keyring_error = self._keyring()
        try:
            return bool(keyring.get_password(KEYRING_SERVICE, environment))
        except keyring_error:
            return False

    def save(self, environment: str, data: dict[str, Any]) -> None:
        keyring, keyring_error = self._keyring()
        try:
            keyring.set_password(KEYRING_SERVICE, environment, json.dumps(data))
        except keyring_error as exc:
            raise AuthError(f"Could not save your Optiply sign-in in the OS credential store ({type(exc).__name__})") from None

    def clear(self, environment: str) -> None:
        keyring, keyring_error = self._keyring()
        try:
            keyring.delete_password(KEYRING_SERVICE, environment)
        except keyring_error:  # absent entry or no store: nothing to clear
            pass


def _lock_path(environment: str) -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "optiply-sdk"
    base.mkdir(parents=True, exist_ok=True)
    return base / f"refresh-{environment}.lock"


@contextmanager
def _refresh_lock(environment: str) -> Iterator[None]:
    """Serialise refreshes across processes. The lock file holds no data."""
    try:
        handle = open(_lock_path(environment), "a+b")
    except OSError:  # no writable home: fall back to the in-process lock only
        yield
        return
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    continue
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


# ── HTTP helpers ────────────────────────────────────────────────────────────

def _error_text(response: httpx.Response) -> tuple[str, str]:
    try:
        body = response.json()
    except ValueError:
        return "http_" + str(response.status_code), ""
    if not isinstance(body, dict):
        return "http_" + str(response.status_code), ""
    return str(body.get("error") or response.status_code), str(body.get("error_description") or "")


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        raise AuthError("The login service returned an unreadable response") from None
    if not isinstance(data, dict):
        raise AuthError("The login service returned an unexpected response")
    return data


def _post_form(http: httpx.Client, url: str, form: dict[str, str]) -> httpx.Response:
    try:
        return http.post(url, data=form, headers={"Accept": "application/json"}, follow_redirects=False)
    except httpx.HTTPError:
        raise AuthError("Could not reach the Optiply login service") from None


def _userinfo_email(http: httpx.Client, client: LoginClient, access_token: str) -> str | None:
    try:
        response = http.get(f"{client.domain}/userinfo", headers={"Authorization": f"Bearer {access_token}"})
        return response.json().get("email") if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError, AttributeError):
        return None


def _revoke(http: httpx.Client, client: LoginClient, refresh_token: str) -> bool:
    try:
        response = http.post(f"{client.domain}/oauth/revoke", json={"client_id": client.client_id, "token": refresh_token})
        return response.status_code == 200
    except httpx.HTTPError:
        return False


# ── the signed-in person as a token provider ────────────────────────────────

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
                with _refresh_lock(self.environment):
                    self._refresh()
            assert self._token is not None
            return self._token

    def invalidate(self) -> None:
        with self._lock:
            self._token = None
            self._expires_at = 0.0

    def _stored_refresh_token(self) -> str | None:
        try:
            data = self._store.load(self.environment)
        except AuthError:
            return None
        return data.get("refresh_token") if data else None

    def _refresh(self) -> None:
        # Another process may have rotated the token since we read it: start
        # from the stored one (we hold the cross-process lock).
        stored = self._stored_refresh_token()
        if stored and stored != self._refresh_token:
            self._refresh_token = stored
        response = _post_form(self._http, self._client.token_url, {
            "grant_type": "refresh_token",
            "client_id": self._client.client_id,
            "refresh_token": self._refresh_token,
        })
        if response.status_code != 200:
            error, _ = _error_text(response)
            if error in ("invalid_grant", "unauthorized_client", "access_denied"):
                # Forget the sign-in only if it is still the one that failed:
                # a newer `optiply login` must survive an old process.
                if self._stored_refresh_token() == self._refresh_token:
                    self._store.clear(self.environment)
                raise AuthError("Your Optiply sign-in has expired or was revoked. Run `optiply login` again.")
            raise AuthError(f"Refreshing your Optiply sign-in failed ({error})")
        data = _json(response)
        token = data.get("access_token")
        if not token:
            raise AuthError("Sign-in refresh returned no access token")
        self._token = token
        self._expires_at = time.time() + max(int(data.get("expires_in", 3600)) - EXPIRY_SKEW_SECONDS, 30)
        rotated = data.get("refresh_token")
        if rotated and rotated != self._refresh_token:
            self._refresh_token = rotated
            try:
                self._store.save(self.environment, {"refresh_token": rotated, "email": self.email})
            except AuthError as exc:
                # The access token is valid; keep working in this process.
                logger.warning("%s; this process keeps working, but the next one may need `optiply login`.", exc)


# ── sign-in flows ───────────────────────────────────────────────────────────

def _finish(environment: str, client: LoginClient, data: dict[str, Any], http: httpx.Client,
            store: TokenStore) -> dict[str, Any]:
    refresh_token = data.get("refresh_token")
    access_token = data.get("access_token")
    if not refresh_token or not access_token:
        raise AuthError("The login service returned no refresh token; sign-in was not saved")
    email = _userinfo_email(http, client, access_token)
    previous = None
    try:
        previous = (store.load(environment) or {}).get("refresh_token")
    except AuthError:
        pass
    try:
        store.save(environment, {"refresh_token": refresh_token, "email": email})
    except AuthError:
        _revoke(http, client, refresh_token)  # do not leave an unusable grant alive
        raise
    if previous and previous != refresh_token:
        _revoke(http, client, previous)  # the earlier sign-in on this machine is replaced
    return {"environment": environment, "email": email}


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} | Optiply</title><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#f4f6fa;color:#1c2b4a;font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:28rem;margin:1rem;padding:2.5rem;border:1px solid #dfe3eb;border-radius:12px;background:#fff;text-align:center}}
h1{{margin:0 0 .5rem;font-size:1.4rem}}p{{margin:.25rem 0;color:#525f7a}}a{{color:#2563eb}}
@media (prefers-color-scheme:dark){{body{{background:#141b2d;color:#e6e9f0}}main{{background:#1c2438;border-color:#2c3650}}p{{color:#aab3c5}}a{{color:#7aa7ff}}}}
</style></head><body><main><h1>{title}</h1><p>{text}</p><p><a href="{docs}">Optiply developer docs</a></p></main>
<script>history.replaceState(null,"","/callback")</script></body></html>"""


class _CallbackServer(http.server.HTTPServer):
    # SO_REUSEADDR off: on Windows it would let us "bind" a port another
    # program already listens on, so the busy-port fallback would not work.
    allow_reuse_address = False
    expected_state: str = ""
    result: dict[str, str] | None = None


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    timeout = 5  # an idle connection (a browser preconnect) cannot hold the server

    def _page(self, status: int, title: str, text: str) -> None:
        body = _PAGE.format(title=title, text=text, docs=DOCS_URL).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        parts = urlsplit(self.path)
        if parts.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("state") != self.server.expected_state:  # type: ignore[attr-defined]
            # Not our sign-in (a stray or forged request): ignore it and keep waiting.
            self._page(400, "Not this sign-in", "This request does not belong to the sign-in in your terminal.")
            return
        self.server.result = query  # type: ignore[attr-defined]
        if "code" in query:
            self._page(200, "Signed in to Optiply", "You can close this window and return to your terminal.")
        else:
            self._page(200, "Sign-in did not complete", "Return to your terminal for details.")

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
    store = store or TokenStore()
    store.ensure_secure()
    http = http or httpx.Client(timeout=30.0)
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(32)
    server, port = _bind_callback_server(client.callback_ports)
    server.expected_state = state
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
    return _finish(environment, client, _json(response), http, store)


def login_device(environment: str = "production", *, echo: Callable[[str], Any] = _say,
                 sleep: Callable[[float], Any] = time.sleep, http: httpx.Client | None = None,
                 store: TokenStore | None = None) -> dict[str, Any]:
    """Sign in with a code confirmed on another device (device authorization grant)."""
    client = login_client(environment)
    store = store or TokenStore()
    store.ensure_secure()
    http = http or httpx.Client(timeout=30.0)
    response = _post_form(http, f"{client.domain}/oauth/device/code", {
        "client_id": client.client_id, "audience": client.audience, "scope": SCOPE,
    })
    if response.status_code != 200:
        error, description = _error_text(response)
        raise AuthError(f"Could not start sign-in: {description or error}")
    device = _json(response)
    for field in ("device_code", "user_code", "verification_uri"):
        if not device.get(field):
            raise AuthError("The login service returned an incomplete sign-in code")
    where = device.get("verification_uri_complete") or device["verification_uri"]
    echo(f"To sign in to Optiply, open {where}\nand confirm the code {device['user_code']}. Waiting...")
    interval = float(device.get("interval", 5))
    deadline = time.monotonic() + float(device.get("expires_in", 900))
    while time.monotonic() < deadline:
        sleep(interval)
        try:
            response = _post_form(http, client.token_url, {
                "grant_type": DEVICE_GRANT, "client_id": client.client_id, "device_code": device["device_code"],
            })
        except AuthError:
            interval += 5  # network trouble: back off and keep polling until the code expires
            continue
        if response.status_code == 200:
            return _finish(environment, client, _json(response), http, store)
        if response.status_code >= 500:
            interval += 5
            continue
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
           store: TokenStore | None = None) -> str:
    """Revoke the stored refresh token and forget it. Returns "signed_out",
    "forgotten" (revocation failed; the token still expires on its own) or
    "not_signed_in"."""
    client = login_client(environment)
    store = store or TokenStore()
    try:
        data = store.load(environment)
    except AuthError:
        data = None
    if not data:
        if store.exists(environment):  # an unreadable entry: still remove it
            store.clear(environment)
            return "forgotten"
        return "not_signed_in"
    own_http = http is None
    http = http or httpx.Client(timeout=30.0)
    try:
        revoked = _revoke(http, client, data["refresh_token"])
    finally:
        if own_http:
            http.close()
    store.clear(environment)
    return "signed_out" if revoked else "forgotten"


def status(environment: str = "production", *, store: TokenStore | None = None) -> dict[str, Any] | None:
    """Who is signed in, without any token."""
    data = (store or TokenStore()).load(environment) if environment in LOGIN_CLIENTS else None
    return {"environment": environment, "email": data.get("email")} if data else None
