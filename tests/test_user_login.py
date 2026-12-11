"""Offline tests for customer sign-in (optiply/login.py, optiply/cli.py).

No network and no OS credential store: Auth0 is an httpx.MockTransport whose
handlers follow the real endpoint shapes (probed live 2026-12-11 against
login.optiply.com: /oauth/device/code returns device_code, user_code,
verification_uri, verification_uri_complete, expires_in, interval), and the
credential store is an in-memory fake.
"""
import base64
import hashlib
import socket
import threading
import urllib.request
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from optiply import OptiplyClient, OptiplyError, cli, login
from optiply.auth import AuthError
from optiply.login import LoginClient, UserLogin

SHOP = "00000000-0000-4000-8000-000000000001"


class MemoryStore(login.TokenStore):
    def __init__(self, data=None):
        self.data = dict(data or {})

    def load(self, environment):
        return self.data.get(environment)

    def save(self, environment, data):
        self.data[environment] = dict(data)

    def clear(self, environment):
        self.data.pop(environment, None)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def one_port(monkeypatch):
    port = free_port()
    real = login.LOGIN_CLIENTS["production"]
    monkeypatch.setattr(login, "LOGIN_CLIENTS", {"production": LoginClient(real.domain, real.client_id, real.audience, (port,))})
    return port


def auth0(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def form(request):
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def browser_that_returns(query_for):
    """A stand-in for webbrowser.open: follows the authorize URL to the loopback
    callback with the query query_for(authorize_params) returns."""
    seen = {}

    def open_browser(url):
        params = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        seen.update(params)
        callback = params["redirect_uri"] + "?" + "&".join(f"{k}={v}" for k, v in query_for(params).items())
        threading.Thread(target=lambda: urllib.request.urlopen(callback, timeout=5).read(), daemon=True).start()

    return open_browser, seen


# ── browser sign-in ─────────────────────────────────────────────────────────

def test_browser_sign_in_uses_pkce_and_stores_only_refresh_token_and_email(one_port):
    store = MemoryStore()
    open_browser, authorize = browser_that_returns(lambda p: {"code": "fixture-code", "state": p["state"]})

    def handle(request):
        if request.url.path == "/oauth/token":
            body = form(request)
            assert body["grant_type"] == "authorization_code"
            assert body["client_id"] == login.LOGIN_CLIENTS["production"].client_id
            assert body["redirect_uri"] == authorize["redirect_uri"]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            assert challenge == authorize["code_challenge"], "the verifier must match the challenge sent"
            assert "client_secret" not in body
            return httpx.Response(200, json={"access_token": "fixture-access", "refresh_token": "fixture-refresh", "expires_in": 3600})
        if request.url.path == "/userinfo":
            assert request.headers["authorization"] == "Bearer fixture-access"
            return httpx.Response(200, json={"email": "buyer@example.com"})
        raise AssertionError(request.url)

    result = login.login_browser(open_browser=open_browser, echo=lambda _: None, http=auth0(handle), store=store, timeout=10)
    assert result == {"environment": "production", "email": "buyer@example.com"}
    assert authorize["code_challenge_method"] == "S256"
    assert authorize["audience"] == "https://api.optiply.com/internal"
    assert authorize["redirect_uri"] == f"http://127.0.0.1:{one_port}/callback"
    assert "offline_access" in authorize["scope"].split()
    assert store.data == {"production": {"refresh_token": "fixture-refresh", "email": "buyer@example.com"}}


def test_browser_sign_in_rejects_a_callback_for_another_request(one_port):
    open_browser, _ = browser_that_returns(lambda p: {"code": "fixture-code", "state": "forged"})
    with pytest.raises(AuthError, match="state mismatch"):
        login.login_browser(open_browser=open_browser, echo=lambda _: None,
                            http=auth0(lambda r: pytest.fail("no token request on a state mismatch")),
                            store=MemoryStore(), timeout=10)


def test_browser_sign_in_reports_a_refused_login(one_port):
    open_browser, _ = browser_that_returns(lambda p: {"error": "access_denied", "error_description": "User%20cancelled", "state": p["state"]})
    with pytest.raises(AuthError, match="User cancelled"):
        login.login_browser(open_browser=open_browser, echo=lambda _: None,
                            http=auth0(lambda r: pytest.fail("no token request")), store=MemoryStore(), timeout=10)


def test_browser_sign_in_points_to_device_flow_when_ports_are_busy(one_port):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", one_port))
        busy.listen()
        with pytest.raises(AuthError, match="--device"):
            login.login_browser(open_browser=lambda url: pytest.fail("no browser"), echo=lambda _: None,
                                http=auth0(lambda r: pytest.fail("no request")), store=MemoryStore(), timeout=1)


def test_registered_callback_ports_are_fixed_loopback_ports():
    client = login.LOGIN_CLIENTS["production"]
    assert client.callback_ports == (8765, 8766, 8767)  # exactly the Auth0 app's allowed callbacks
    assert client.token_url == "https://login.optiply.com/oauth/token"


# ── device sign-in ──────────────────────────────────────────────────────────

def test_device_sign_in_waits_slows_down_and_finishes():
    store = MemoryStore()
    polls, sleeps, said = [], [], []

    def handle(request):
        if request.url.path == "/oauth/device/code":
            body = form(request)
            assert body["audience"] == "https://api.optiply.com/internal"
            return httpx.Response(200, json={"device_code": "fixture-device", "user_code": "ABCD-EFGH",
                                             "verification_uri": "https://login.optiply.com/activate",
                                             "verification_uri_complete": "https://login.optiply.com/activate?user_code=ABCD-EFGH",
                                             "expires_in": 900, "interval": 5})
        if request.url.path == "/oauth/token":
            body = form(request)
            assert body["grant_type"] == login.DEVICE_GRANT and body["device_code"] == "fixture-device"
            polls.append(1)
            if len(polls) == 1:
                return httpx.Response(403, json={"error": "authorization_pending"})
            if len(polls) == 2:
                return httpx.Response(429, json={"error": "slow_down"})
            return httpx.Response(200, json={"access_token": "fixture-access", "refresh_token": "fixture-refresh", "expires_in": 3600})
        if request.url.path == "/userinfo":
            return httpx.Response(200, json={"email": "buyer@example.com"})
        raise AssertionError(request.url)

    result = login.login_device(echo=said.append, sleep=sleeps.append, http=auth0(handle), store=store)
    assert result["email"] == "buyer@example.com"
    assert sleeps == [5.0, 5.0, 10.0], "slow_down adds 5 seconds to the interval"
    assert "ABCD-EFGH" in said[0] and "activate" in said[0]
    assert store.data["production"]["refresh_token"] == "fixture-refresh"


def test_device_sign_in_stops_on_denied_access():
    def handle(request):
        if request.url.path == "/oauth/device/code":
            return httpx.Response(200, json={"device_code": "d", "user_code": "U", "verification_uri_complete": "https://x/activate",
                                             "expires_in": 900, "interval": 1})
        return httpx.Response(403, json={"error": "access_denied", "error_description": "User refused"})

    with pytest.raises(AuthError, match="User refused"):
        login.login_device(echo=lambda _: None, sleep=lambda _: None, http=auth0(handle), store=MemoryStore())


# ── refresh, revocation, status ─────────────────────────────────────────────

def test_refresh_reuses_access_token_saves_rotated_refresh_token_and_refreshes_after_invalidate():
    store = MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    sent = []

    def handle(request):
        body = form(request)
        assert body["grant_type"] == "refresh_token" and "client_secret" not in body
        sent.append(body["refresh_token"])
        return httpx.Response(200, json={"access_token": f"a{len(sent)}", "refresh_token": f"r{len(sent) + 1}", "expires_in": 3600})

    user = UserLogin.from_store("production", store=store, http=auth0(handle))
    assert user.token() == "a1" and user.token() == "a1", "cached until expiry"
    assert store.data["production"]["refresh_token"] == "r2", "rotated refresh token is kept"
    user.invalidate()
    assert user.token() == "a2"
    assert sent == ["r1", "r2"], "the rotated token is the one used next"
    assert not any(token in repr(user) for token in ("a1", "a2", "r1", "r2", "r3")), "no token in repr"


def test_revoked_sign_in_is_forgotten_and_says_to_sign_in_again():
    store = MemoryStore({"production": {"refresh_token": "revoked", "email": None}})
    user = UserLogin.from_store("production", store=store,
                                http=auth0(lambda r: httpx.Response(403, json={"error": "invalid_grant"})))
    with pytest.raises(AuthError, match="optiply login"):
        user.token()
    assert store.data == {}


def test_logout_revokes_then_forgets():
    store = MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    revoked = []

    def handle(request):
        assert request.url.path == "/oauth/revoke"
        revoked.append(request.read())
        return httpx.Response(200)

    assert login.logout(http=auth0(handle), store=store) is True
    assert b"r1" in revoked[0] and store.data == {}
    assert login.logout(http=auth0(lambda r: pytest.fail("nothing to revoke")), store=store) is False


def test_status_shows_the_email_never_a_token(capsys, monkeypatch):
    store = MemoryStore({"production": {"refresh_token": "secret-refresh", "email": "buyer@example.com"}})
    monkeypatch.setattr(login, "TokenStore", lambda: store)
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "buyer@example.com" in out and "secret-refresh" not in out


def test_acceptance_has_no_sign_in_yet():
    with pytest.raises(AuthError, match="production only"):
        login.login_client("acceptance")
    assert UserLogin.from_store("acceptance", store=MemoryStore({"acceptance": {"refresh_token": "x"}})) is None


# ── client identity order and hosts ─────────────────────────────────────────

@pytest.fixture
def no_env_credentials(monkeypatch):
    for name in ("OPTIPLY_BEARER_TOKEN", "OPTIPLY_CLIENT_ID", "OPTIPLY_CLIENT_SECRET", "OPTIPLY_APP_BEARER_TOKEN", "OPTIPLY_BASE_URL"):
        monkeypatch.delenv(name, raising=False)


def signed_in(monkeypatch, handler):
    store = MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    http = auth0(handler)
    monkeypatch.setattr(UserLogin, "from_store", classmethod(lambda cls, env, store_=None, http_=None, **kw: UserLogin(env, "r1", "buyer@example.com", store, http) if env == "production" else None))
    return http


def api_and_token_handler(seen):
    def handle(request):
        if request.url.host == "login.optiply.com":
            return httpx.Response(200, json={"access_token": "user-access", "refresh_token": "r2", "expires_in": 3600})
        seen.append((request.url.host, request.headers.get("authorization")))
        return httpx.Response(200, json={"ok": True})
    return handle


def test_client_uses_the_stored_sign_in_for_api_and_app_hosts(monkeypatch, no_env_credentials):
    seen = []
    http = signed_in(monkeypatch, api_and_token_handler(seen))
    c = OptiplyClient(default_webshop_uuid=SHOP, user_uuid="00000000-0000-4000-8000-000000000009")
    assert c.auth_mode == "user_sign_in"
    c._http = http
    c.call("DashboardService_getLatestWebshopMetrics", path_params={"webshopUuid": SHOP})
    c.call("Frontend_agents_v1_notes_get", path_params={"webshopUuid": SHOP})
    assert seen == [("api.optiply.com", "Bearer user-access"), ("app.optiply.com", "Bearer user-access")]


def test_explicit_credentials_win_over_the_stored_sign_in(monkeypatch, no_env_credentials):
    signed_in(monkeypatch, lambda r: pytest.fail("the stored sign-in must not be used"))
    assert OptiplyClient(bearer_token="pasted").auth_mode == "bearer_token"
    monkeypatch.setenv("OPTIPLY_CLIENT_ID", "svc")
    monkeypatch.setenv("OPTIPLY_CLIENT_SECRET", "svc-secret")
    assert OptiplyClient().auth_mode == "service_credentials"


def test_service_credentials_are_still_never_sent_to_the_app_host(no_env_credentials, monkeypatch):
    monkeypatch.setenv("OPTIPLY_CLIENT_ID", "svc")
    monkeypatch.setenv("OPTIPLY_CLIENT_SECRET", "svc-secret")
    c = OptiplyClient(default_webshop_uuid=SHOP)
    with pytest.raises(OptiplyError, match="app_bearer_token or `optiply login`"):
        c.call("Frontend_agents_v1_notes_get", path_params={"webshopUuid": SHOP})


def test_half_configured_service_credentials_still_fail_loudly(no_env_credentials, monkeypatch):
    monkeypatch.setenv("OPTIPLY_CLIENT_ID", "svc")
    with pytest.raises(AuthError, match="OPTIPLY_CLIENT_SECRET"):
        OptiplyClient()


def test_no_identity_at_all_explains_every_option(monkeypatch, no_env_credentials):
    monkeypatch.setattr(UserLogin, "from_store", classmethod(lambda cls, env, **kw: None))
    with pytest.raises(OptiplyError, match="optiply login.*OPTIPLY_BEARER_TOKEN.*OPTIPLY_CLIENT_ID"):
        OptiplyClient()


# ── downstream vendoring ────────────────────────────────────────────────────

# optiply-agent vendors exactly these files into one flat package
# (scripts/sync_sdk_vendor.py, VENDORED_FILES, in that repository). login.py
# and cli.py are not among them, so the vendored client must import and run
# with a bearer token without them.
AGENT_VENDORED_FILES = [
    "optiply/__init__.py", "optiply/auth.py", "optiply/client.py", "optiply/environments.py",
    "optiply/spec.py", "optiply/params.py", "optiply/read_audit.py", "optiply/external_surface.json",
    "optiply/acceptance_surface.json", "optiply/production_surface.json", "optiply/production_surface.py",
    "api_swagger.json",
]


def test_agent_vendored_file_set_still_works_without_login_module(tmp_path):
    import pathlib
    import shutil
    import subprocess
    import sys

    root = pathlib.Path(__file__).resolve().parents[1]
    package = tmp_path / "optiply_sdk"
    package.mkdir()
    for name in AGENT_VENDORED_FILES:
        shutil.copy(root / name, package / pathlib.Path(name).name)
    script = (
        f"import sys; sys.path.insert(0, {str(tmp_path)!r})\n"
        "import optiply_sdk\n"
        "c = optiply_sdk.OptiplyClient(bearer_token='vendored-fixture')\n"
        "assert c.auth_mode == 'bearer_token'\n"
        "assert 'optiply_sdk.login' not in sys.modules\n"
        "print('ok')\n"
    )
    result = subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path, capture_output=True, text=True,
                            env={"PATH": "", "OPTIPLY_SPEC_PATH": str(package / "api_swagger.json")})
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "ok"
