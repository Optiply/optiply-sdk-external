"""Offline tests for customer sign-in (optiply/login.py, optiply/cli.py).

No network and no real OS credential store. Auth0 is an httpx.MockTransport
whose handlers follow the real endpoint shapes: /oauth/device/code was probed
live 2026-12-11 against login.optiply.com (device_code, user_code,
verification_uri, verification_uri_complete, expires_in, interval), and the
device, browser and refresh flows completed live the same day. The credential
store is an in-memory fake, or a fake `keyring` backend for the TokenStore
paths.
"""
import base64
import hashlib
import socket
import threading
import time
import urllib.request
from urllib.parse import parse_qs, urlsplit

import httpx
import keyring
import keyring.backend
import pytest
from keyring.errors import KeyringLocked, PasswordSetError

from optiply import OptiplyClient, OptiplyError, cli, login
from optiply.auth import AuthError
from optiply.login import LoginClient, TokenStore, UserLogin

SHOP = "00000000-0000-4000-8000-000000000001"


@pytest.fixture(autouse=True)
def lock_files_in_tmp(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


class MemoryStore(TokenStore):
    def __init__(self, data=None, fail_save=False):
        self.data = dict(data or {})
        self.fail_save = fail_save

    def ensure_secure(self):
        return None

    def load(self, environment):
        return self.data.get(environment)

    def exists(self, environment):
        return environment in self.data

    def save(self, environment, data):
        if self.fail_save:
            raise AuthError("Could not save your Optiply sign-in in the OS credential store (PasswordSetError)")
        self.data[environment] = dict(data)

    def clear(self, environment):
        self.data.pop(environment, None)


class FakeBackend(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self, raise_on=None):
        super().__init__()
        self.values = {}
        self.raise_on = raise_on or {}

    def get_password(self, service, username):
        if "get" in self.raise_on:
            raise self.raise_on["get"]
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        if "set" in self.raise_on:
            raise self.raise_on["set"]
        self.values[(service, username)] = password

    def delete_password(self, service, username):
        self.values.pop((service, username), None)


@pytest.fixture
def fake_keyring():
    previous = keyring.get_keyring()
    backend = FakeBackend()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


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


def get(url):
    try:
        return urllib.request.urlopen(url, timeout=5).status
    except urllib.error.HTTPError as exc:
        return exc.code


def browser_that_returns(query_for, before=None):
    """A stand-in for webbrowser.open: follows the authorize URL to the
    loopback callback with the query query_for(authorize_params) returns,
    after optionally sending `before` requests first."""
    seen = {}

    def open_browser(url):
        params = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        seen.update(params)

        def run():
            for extra in before or []:
                seen.setdefault("before_status", []).append(get(params["redirect_uri"] + extra))
            get(params["redirect_uri"] + "?" + "&".join(f"{k}={v}" for k, v in query_for(params).items()))

        threading.Thread(target=run, daemon=True).start()

    return open_browser, seen


def token_ok(request):
    if request.url.path == "/oauth/token":
        return httpx.Response(200, json={"access_token": "fixture-access", "refresh_token": "fixture-refresh", "expires_in": 3600})
    if request.url.path == "/userinfo":
        return httpx.Response(200, json={"email": "buyer@example.com"})
    if request.url.path == "/oauth/revoke":
        return httpx.Response(200)
    raise AssertionError(request.url)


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
        return token_ok(request)

    result = login.login_browser(open_browser=open_browser, echo=lambda _: None, http=auth0(handle), store=store, timeout=10)
    assert result == {"environment": "production", "email": "buyer@example.com"}
    assert authorize["code_challenge_method"] == "S256"
    assert authorize["audience"] == "https://api.optiply.com/internal"
    assert authorize["redirect_uri"] == f"http://127.0.0.1:{one_port}/callback"
    assert "offline_access" in authorize["scope"].split()
    assert store.data == {"production": {"refresh_token": "fixture-refresh", "email": "buyer@example.com"}}


def test_stray_callbacks_are_ignored_and_the_real_one_still_signs_in(one_port):
    open_browser, seen = browser_that_returns(lambda p: {"code": "fixture-code", "state": p["state"]},
                                              before=["?code=stray&state=forged", "?code=nostate"])
    result = login.login_browser(open_browser=open_browser, echo=lambda _: None, http=auth0(token_ok), store=MemoryStore(), timeout=10)
    assert result["email"] == "buyer@example.com"
    assert seen["before_status"] == [400, 400]


def test_an_idle_connection_cannot_hold_the_sign_in_past_its_deadline(one_port):
    idle = []
    outcome = []

    def open_and_idle(url):
        idle.append(socket.create_connection(("127.0.0.1", one_port)))  # connects, sends nothing

    def run():
        try:
            login.login_browser(open_browser=open_and_idle, echo=lambda _: None, http=auth0(token_ok),
                                store=MemoryStore(), timeout=1)
        except AuthError as exc:
            outcome.append(str(exc))

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout=10)  # watchdog: without the handler timeout this never returns
    for sock in idle:
        sock.close()
    assert not worker.is_alive(), "an idle connection held the sign-in past its deadline"
    assert outcome and "timed out" in outcome[0]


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


def test_a_new_sign_in_revokes_the_one_it_replaces(one_port):
    store = MemoryStore({"production": {"refresh_token": "old-refresh", "email": "buyer@example.com"}})
    revoked = []

    def handle(request):
        if request.url.path == "/oauth/revoke":
            revoked.append(request.read())
        return token_ok(request)

    open_browser, _ = browser_that_returns(lambda p: {"code": "fixture-code", "state": p["state"]})
    login.login_browser(open_browser=open_browser, echo=lambda _: None, http=auth0(handle), store=store, timeout=10)
    assert store.data["production"]["refresh_token"] == "fixture-refresh"
    assert len(revoked) == 1 and b"old-refresh" in revoked[0]


# ── device sign-in ──────────────────────────────────────────────────────────

def device_code_response(**overrides):
    body = {"device_code": "fixture-device", "user_code": "ABCD-EFGH",
            "verification_uri": "https://login.optiply.com/activate",
            "verification_uri_complete": "https://login.optiply.com/activate?user_code=ABCD-EFGH",
            "expires_in": 900, "interval": 5}
    body.update(overrides)
    return httpx.Response(200, json={k: v for k, v in body.items() if v is not None})


def test_device_sign_in_waits_slows_down_survives_outages_and_finishes():
    store = MemoryStore()
    polls, sleeps, said = [], [], []
    replies = [httpx.Response(403, json={"error": "authorization_pending"}),
               httpx.Response(429, json={"error": "slow_down"}),
               httpx.Response(503, text="upstream unavailable")]

    def handle(request):
        if request.url.path == "/oauth/device/code":
            assert form(request)["audience"] == "https://api.optiply.com/internal"
            return device_code_response()
        if request.url.path == "/oauth/token":
            body = form(request)
            assert body["grant_type"] == login.DEVICE_GRANT and body["device_code"] == "fixture-device"
            polls.append(1)
            if len(polls) <= len(replies):
                return replies[len(polls) - 1]
        return token_ok(request)

    result = login.login_device(echo=said.append, sleep=sleeps.append, http=auth0(handle), store=store)
    assert result["email"] == "buyer@example.com"
    assert sleeps == [5.0, 5.0, 10.0, 15.0], "slow_down and a 5xx each add 5 seconds"
    assert "ABCD-EFGH" in said[0] and "activate" in said[0]
    assert store.data["production"]["refresh_token"] == "fixture-refresh"


def test_device_sign_in_without_complete_uri_shows_the_plain_one():
    said = []

    def handle(request):
        if request.url.path == "/oauth/device/code":
            return device_code_response(verification_uri_complete=None)
        return token_ok(request)

    login.login_device(echo=said.append, sleep=lambda _: None, http=auth0(handle), store=MemoryStore())
    assert "https://login.optiply.com/activate\n" in said[0] and "ABCD-EFGH" in said[0]


@pytest.mark.parametrize("error,match", [("access_denied", "User refused"), ("expired_token", "expired")])
def test_device_sign_in_stops_on_denied_or_expired(error, match):
    def handle(request):
        if request.url.path == "/oauth/device/code":
            return device_code_response(interval=1)
        return httpx.Response(403, json={"error": error, "error_description": "User refused"})

    with pytest.raises(AuthError, match=match):
        login.login_device(echo=lambda _: None, sleep=lambda _: None, http=auth0(handle), store=MemoryStore())


def test_no_secure_store_is_detected_before_the_person_signs_in():
    previous = keyring.get_keyring()
    from keyring.backends import fail
    keyring.set_keyring(fail.Keyring())
    try:
        with pytest.raises(AuthError, match="No secure OS credential store"):
            login.login_device(echo=lambda _: None, sleep=lambda _: None,
                               http=auth0(lambda r: pytest.fail("no request before the store is known to work")))
    finally:
        keyring.set_keyring(previous)


# ── refresh, rotation across processes, revocation ──────────────────────────

def rotating_auth0(valid):
    """Auth0 with reuse detection: each refresh token works once."""
    sent = []

    def handle(request):
        body = form(request)
        assert body["grant_type"] == "refresh_token" and "client_secret" not in body
        sent.append(body["refresh_token"])
        if body["refresh_token"] not in valid:
            return httpx.Response(403, json={"error": "invalid_grant"})
        valid.discard(body["refresh_token"])
        new = f"r{len(sent) + 1}"
        valid.add(new)
        return httpx.Response(200, json={"access_token": f"a{len(sent)}", "refresh_token": new, "expires_in": 3600})

    return handle, sent


def test_refresh_reuses_access_token_and_saves_the_rotated_refresh_token():
    store = MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    handle, sent = rotating_auth0({"r1"})
    user = UserLogin.from_store("production", store=store, http=auth0(handle))
    assert user.token() == "a1" and user.token() == "a1", "cached until expiry"
    assert store.data["production"]["refresh_token"] == "r2"
    user.invalidate()
    assert user.token() == "a2"
    assert sent == ["r1", "r2"]
    assert not any(token in repr(user) for token in ("a1", "a2", "r1", "r2", "r3")), "no token in repr"


def test_two_processes_sharing_one_sign_in_do_not_revoke_each_other():
    store = MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    handle, sent = rotating_auth0({"r1"})
    first = UserLogin.from_store("production", store=store, http=auth0(handle))
    second = UserLogin.from_store("production", store=store, http=auth0(handle))  # also read r1
    first.token()
    second.token()  # must start from the rotated, stored token, not its stale r1
    assert sent == ["r1", "r2"]
    assert store.data["production"]["refresh_token"] == "r3"


def test_a_revoked_sign_in_is_forgotten_but_a_newer_one_survives():
    store = MemoryStore({"production": {"refresh_token": "revoked", "email": None}})
    user = UserLogin.from_store("production", store=store,
                                http=auth0(lambda r: httpx.Response(403, json={"error": "invalid_grant"})))
    with pytest.raises(AuthError, match="optiply login"):
        user.token()
    assert store.data == {}

    # An old process still holding a revoked token, after `optiply login` stored
    # a fresh one: it switches to the fresh one instead of wiping it.
    store = MemoryStore({"production": {"refresh_token": "stale", "email": None}})
    handle, sent = rotating_auth0({"fresh-login"})
    old_process = UserLogin.from_store("production", store=store, http=auth0(handle))
    store.data["production"] = {"refresh_token": "fresh-login", "email": "buyer@example.com"}
    assert old_process.token() == "a1"
    assert sent == ["fresh-login"] and store.data["production"]["refresh_token"] == "r2"


def test_a_failure_clears_only_the_token_that_failed():
    store = MemoryStore({"production": {"refresh_token": "mine", "email": None}})

    def handle(request):
        store.data["production"] = {"refresh_token": "someone-elses", "email": None}  # stored meanwhile
        return httpx.Response(403, json={"error": "invalid_grant"})

    user = UserLogin.from_store("production", store=store, http=auth0(handle))
    with pytest.raises(AuthError):
        user.token()
    assert store.data["production"]["refresh_token"] == "someone-elses"


def test_a_failed_save_keeps_this_process_working(caplog):
    store = MemoryStore({"production": {"refresh_token": "r1", "email": None}}, fail_save=True)
    handle, _ = rotating_auth0({"r1"})
    user = UserLogin.from_store("production", store=store, http=auth0(handle))
    assert user.token() == "a1"
    assert "next one may need `optiply login`" in caplog.text


def test_logout_revokes_then_forgets_and_reports_a_failed_revocation():
    store = MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    revoked = []

    def handle(request):
        assert request.url.path == "/oauth/revoke"
        revoked.append(request.read())
        return httpx.Response(200)

    assert login.logout(http=auth0(handle), store=store) == "signed_out"
    assert b"r1" in revoked[0] and store.data == {}
    assert login.logout(http=auth0(lambda r: pytest.fail("nothing to revoke")), store=store) == "not_signed_in"

    store = MemoryStore({"production": {"refresh_token": "r1"}})
    assert login.logout(http=auth0(lambda r: httpx.Response(503)), store=store) == "forgotten"
    assert store.data == {}


# ── the real TokenStore over a keyring backend ──────────────────────────────

def test_token_store_round_trip_and_corrupt_entry(fake_keyring):
    store = TokenStore()
    store.save("production", {"refresh_token": "r1", "email": "buyer@example.com"})
    assert store.load("production") == {"refresh_token": "r1", "email": "buyer@example.com"}
    fake_keyring.values[(login.KEYRING_SERVICE, "production")] = "not json"
    assert store.load("production") is None
    assert login.logout(store=store, http=auth0(lambda r: pytest.fail("nothing readable to revoke"))) == "forgotten"
    assert store.exists("production") is False


def test_a_locked_store_is_an_auth_error_not_a_crash(fake_keyring):
    fake_keyring.raise_on = {"get": KeyringLocked("locked"), "set": PasswordSetError("-25308")}
    store = TokenStore()
    with pytest.raises(AuthError, match="unlock it"):
        store.load("production")
    with pytest.raises(AuthError, match="Could not save"):
        store.save("production", {"refresh_token": "r1"})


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


# ── client identity order, hosts and the 401 retry ──────────────────────────

@pytest.fixture
def no_env_credentials(monkeypatch):
    for name in ("OPTIPLY_BEARER_TOKEN", "OPTIPLY_CLIENT_ID", "OPTIPLY_CLIENT_SECRET", "OPTIPLY_APP_BEARER_TOKEN", "OPTIPLY_BASE_URL"):
        monkeypatch.delenv(name, raising=False)


def signed_in_client(monkeypatch, handler, store=None, **kwargs):
    """A client whose stored sign-in lives in `store`, with Auth0 and the API
    both served by `handler` through the client's own httpx.Client."""
    store = store or MemoryStore({"production": {"refresh_token": "r1", "email": "buyer@example.com"}})
    monkeypatch.setattr(login, "TokenStore", lambda: store)
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: original(transport=httpx.MockTransport(handler)))
    client = OptiplyClient(**kwargs)
    monkeypatch.setattr(httpx, "Client", original)
    return client, store


def test_client_uses_the_stored_sign_in_for_api_and_app_hosts(monkeypatch, no_env_credentials):
    seen = []

    def handle(request):
        if request.url.host == "login.optiply.com":
            return httpx.Response(200, json={"access_token": "user-access", "refresh_token": "r2", "expires_in": 3600})
        seen.append((request.url.host, request.headers.get("authorization")))
        return httpx.Response(200, json={"ok": True})

    c, _ = signed_in_client(monkeypatch, handle, default_webshop_uuid=SHOP, user_uuid="00000000-0000-4000-8000-000000000009")
    assert c.auth_mode == "user_sign_in" and c._tokens._http is c._http, "one shared httpx.Client"
    c.call("DashboardService_getLatestWebshopMetrics", path_params={"webshopUuid": SHOP})
    c.call("Frontend_agents_v1_notes_get", path_params={"webshopUuid": SHOP})
    assert seen == [("api.optiply.com", "Bearer user-access"), ("app.optiply.com", "Bearer user-access")]


def test_a_401_whose_refresh_fails_says_to_sign_in_again(monkeypatch, no_env_credentials):
    def handle(request):
        if request.url.host == "login.optiply.com":
            if form(request)["refresh_token"] == "r1" and not hasattr(handle, "used"):
                handle.used = True
                return httpx.Response(200, json={"access_token": "expired-access", "refresh_token": "r1", "expires_in": 3600})
            return httpx.Response(403, json={"error": "invalid_grant"})
        return httpx.Response(401, json={"message": "token expired"})

    c, store = signed_in_client(monkeypatch, handle, default_webshop_uuid=SHOP)
    with pytest.raises(AuthError, match="optiply login"):
        c.call("DashboardService_getLatestWebshopMetrics", path_params={"webshopUuid": SHOP})
    assert store.data == {}


def test_a_pasted_bearer_token_keeps_the_original_401(no_env_credentials):
    c = OptiplyClient(bearer_token="pasted", default_webshop_uuid=SHOP)
    c._http = auth0(lambda r: httpx.Response(401, json={"message": "issuer mismatch"}))
    with pytest.raises(OptiplyError) as info:
        c.call("DashboardService_getLatestWebshopMetrics", path_params={"webshopUuid": SHOP})
    assert not isinstance(info.value, AuthError) and info.value.status == 401


def test_explicit_credentials_win_over_the_stored_sign_in(monkeypatch, no_env_credentials):
    monkeypatch.setattr(login, "TokenStore", lambda: pytest.fail("the stored sign-in must not be read"))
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
    monkeypatch.setattr(login, "TokenStore", lambda: MemoryStore())
    with pytest.raises(AuthError, match="optiply login.*OPTIPLY_BEARER_TOKEN.*OPTIPLY_CLIENT_ID"):
        OptiplyClient()
    with pytest.raises(AuthError, match="not available for acceptance"):
        OptiplyClient(base_url="https://api-accept.optiply.com")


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
        "try:\n"
        "    optiply_sdk.OptiplyClient()\n"
        "except Exception as exc:\n"
        "    assert type(exc).__name__ == 'AuthError', type(exc)\n"
        "print('ok')\n"
    )
    result = subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path, capture_output=True, text=True,
                            env={"PATH": "", "OPTIPLY_SPEC_PATH": str(package / "api_swagger.json")})
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "ok"
