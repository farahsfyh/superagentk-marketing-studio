import copy
import secrets
import unittest
from types import SimpleNamespace

from editor.oauth import OAuthBroker, web_client
from editor.plan import PlanError


def config():
    return {
        "EDITOR_WORKSPACE_ID": "test", "EDITOR_ACCESS_PASSWORD": secrets.token_urlsafe(24),
        "GOOGLE_OAUTH_CLIENT_ID": secrets.token_urlsafe(20),
        "GOOGLE_OAUTH_CLIENT_SECRET": secrets.token_urlsafe(24),
        "GOOGLE_OAUTH_REDIRECT_URI": "https://editor.example.test/",
    }


class FakeFlow:
    def __init__(self, client, **options):
        self.options = options
        self.client = client
        self.code = None
        self.credentials = SimpleNamespace(client_id=client["web"]["client_id"],
            client_secret=client["web"]["client_secret"], refresh_token=secrets.token_urlsafe(24))

    def authorization_url(self, **options):
        self.authorization_options = options
        return "https://accounts.google.com/o/oauth2/auth?state=" + self.options["state"], self.options["state"]

    def fetch_token(self, code):
        self.code = code


class OAuthTests(unittest.TestCase):
    def setUp(self):
        self.time = 100
        self.broker = OAuthBroker(clock=lambda: self.time)
        self.config = config()
        self.factory = lambda client, **options: FakeFlow(client, **options)

    def test_server_callback_reconnect_and_private_credentials(self):
        state, url = self.broker.begin(self.config, self.factory)
        value = self.broker.pending[state]
        self.assertTrue(value["flow"].options["autogenerate_code_verifier"])
        self.assertEqual(value["flow"].authorization_options["access_type"], "offline")
        self.assertIsNone(self.broker.take(state, self.config))
        self.broker.complete(state, code=secrets.token_urlsafe(16))
        info = self.broker.take(state, self.config)
        self.assertNotIn(info["refresh_token"], url)
        self.assertNotIn(info["client_secret"], url)
        self.broker.remember_folder(self.config, info, "folder123456")
        self.assertEqual(self.broker.connection(self.config)["folder"], "folder123456")
        with self.assertRaises(PlanError):
            self.broker.complete(state, code="unused")

    def test_another_workspace_cannot_consume_or_access_connection(self):
        state, _ = self.broker.begin(self.config, self.factory)
        self.broker.complete(state, code=secrets.token_urlsafe(16))
        other = {**self.config, "EDITOR_WORKSPACE_ID": "other"}
        with self.assertRaises(PlanError):
            self.broker.take(state, other)
        info = self.broker.take(state, self.config)
        self.assertTrue(info["refresh_token"])
        self.assertIsNone(self.broker.connection(other))

    def test_expired_denied_and_unknown_callbacks(self):
        with self.assertRaises(PlanError):
            self.broker.complete(secrets.token_urlsafe(32), code="unused")
        state, _ = self.broker.begin(self.config, self.factory)
        self.time += 601
        with self.assertRaises(PlanError):
            self.broker.complete(state, code="unused")
        state, _ = self.broker.begin(self.config, self.factory)
        with self.assertRaises(PlanError):
            self.broker.complete(state, denied=True)
        with self.assertRaises(PlanError):
            self.broker.take(state, self.config)

    def test_redirect_is_admin_defined_and_checked(self):
        for redirect in ("http://untrusted.example/", "https://editor.example.test/?code=example",
                         "https://user:pass@editor.example.test/", "//editor.example.test/"):
            with self.assertRaises(PlanError):
                web_client({**self.config, "GOOGLE_OAUTH_REDIRECT_URI": redirect})
        self.assertTrue(web_client({**self.config, "GOOGLE_OAUTH_REDIRECT_URI": "http://localhost:8766/"})["web"])

    def test_same_tab_state_is_single_use_during_exchange(self):
        state, _ = self.broker.begin(self.config, self.factory)
        value = self.broker.pending[state]
        original_fetch = value["flow"].fetch_token

        def nested(code):
            with self.assertRaises(PlanError):
                self.broker.complete(state, code="unused")
            original_fetch(code)
        value["flow"].fetch_token = nested
        self.broker.complete(state, code=secrets.token_urlsafe(16))
        self.assertIsNotNone(self.broker.take(state, self.config))
