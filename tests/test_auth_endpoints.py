"""Offline endpoint-policy regressions; no real credentials or network calls."""
import json
import unittest
from unittest.mock import patch

import httpx

from optiply.auth import AuthError, Credentials, DEFAULT_AUDIENCE, DEFAULT_TOKEN_URL, TokenManager

ENDPOINTS = (
    "https://login.optiply.com/oauth/token",
    "https://optiply.eu.auth0.com/oauth/token",
    "https://optiply-staging.eu.auth0.com/oauth/token",
)


class AuthEndpointTests(unittest.TestCase):
    def test_default_unchanged(self):
        self.assertEqual(Credentials("offline-id", "offline-secret").token_url, ENDPOINTS[0])
        self.assertEqual(DEFAULT_TOKEN_URL, ENDPOINTS[0])

    def test_each_tenant_constructor_env_and_mocked_grant(self):
        for index, endpoint in enumerate(ENDPOINTS):
            with self.subTest(endpoint=endpoint):
                credentials = Credentials(f"offline-client-{index}", "offline-secret", token_url=endpoint)
                with patch.dict("os.environ", {
                    "OPTIPLY_CLIENT_ID": credentials.client_id,
                    "OPTIPLY_CLIENT_SECRET": credentials.client_secret,
                    "OPTIPLY_TOKEN_URL": endpoint,
                }, clear=True):
                    self.assertEqual(Credentials.from_env(), credentials)
                seen = []
                def respond(request):
                    seen.append(request)
                    self.assertEqual(str(request.url), endpoint)
                    self.assertEqual(json.loads(request.content), {
                        "client_id": credentials.client_id,
                        "client_secret": "offline-secret",
                        "audience": DEFAULT_AUDIENCE,
                        "grant_type": "client_credentials",
                    })
                    return httpx.Response(200, json={"access_token": "offline-token", "expires_in": 3600})
                with httpx.Client(transport=httpx.MockTransport(respond)) as http:
                    manager = TokenManager(credentials, http)
                    self.assertEqual(manager.token(), "offline-token")
                    self.assertEqual(manager.token(), "offline-token")
                    self.assertEqual(len(seen), 1)

    def test_unreviewed_urls_rejected_at_construction_and_before_send(self):
        invalid = ["https://other.eu.auth0.com/oauth/token", "https://untrusted.example/oauth/token"]
        for endpoint in ENDPOINTS:
            host = endpoint.split('/')[2]
            invalid.extend([
                endpoint.replace("https:", "http:", 1), endpoint + "/", endpoint + "?x=1",
                endpoint + "#fragment", f"https://user@{host}/oauth/token",
                f"https://{host}.untrusted.example/oauth/token", f"https://{host}:444/oauth/token",
                f"https://{host}/other", f"https://{host}/oauth/%74oken", " " + endpoint,
            ])
        for endpoint in invalid:
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(AuthError):
                    Credentials("offline-id", "offline-secret", token_url=endpoint)
                with patch.dict("os.environ", {
                    "OPTIPLY_CLIENT_ID": "offline-id", "OPTIPLY_CLIENT_SECRET": "offline-secret",
                    "OPTIPLY_TOKEN_URL": endpoint,
                }, clear=True), self.assertRaises(AuthError):
                    Credentials.from_env()
                credentials = Credentials("offline-id", "offline-secret")
                credentials.token_url = endpoint
                with httpx.Client(transport=httpx.MockTransport(lambda r: self.fail("invalid endpoint reached transport"))) as http:
                    with self.assertRaises(AuthError):
                        TokenManager(credentials, http).token()

    def test_redirects_and_error_bodies_remain_blocked_for_every_tenant(self):
        for endpoint in ENDPOINTS:
            for status in (301, 302, 303, 307, 308, 401):
                with self.subTest(endpoint=endpoint, status=status):
                    seen = []
                    def respond(request):
                        seen.append(request)
                        return httpx.Response(status, headers={"location": ENDPOINTS[0]}, text="offline-secret")
                    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as http:
                        with self.assertRaises(AuthError) as error:
                            TokenManager(Credentials("offline-id", "offline-secret", token_url=endpoint), http).token()
                        self.assertEqual(len(seen), 1)
                        self.assertNotIn("offline-secret", str(error.exception))

    def test_transport_errors_suppress_details_for_every_tenant(self):
        for endpoint in ENDPOINTS:
            with self.subTest(endpoint=endpoint):
                def fail(request):
                    raise httpx.ConnectError("offline-secret", request=request)
                with httpx.Client(transport=httpx.MockTransport(fail)) as http:
                    with self.assertRaises(AuthError) as error:
                        TokenManager(Credentials("offline-id", "offline-secret", token_url=endpoint), http).token()
                    self.assertNotIn("offline-secret", str(error.exception))
                    self.assertTrue(error.exception.__suppress_context__)
