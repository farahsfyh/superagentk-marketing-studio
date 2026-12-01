"""Short-lived, server-only OAuth handoff across Streamlit browser tabs."""
import copy
import hashlib
import hmac
import secrets
import threading
import time
from urllib.parse import urlsplit

from .plan import PlanError, require

SCOPES = ["https://www.googleapis.com/auth/drive"]
LIFETIME_SECONDS = 600


def oauth_owner(config):
    parts = (config.get("EDITOR_WORKSPACE_ID", "farah-editor"),
             config.get("GOOGLE_OAUTH_CLIENT_ID", ""), config.get("GOOGLE_OAUTH_CLIENT_SECRET", ""),
             config["EDITOR_ACCESS_PASSWORD"])
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()


def web_client(config):
    required = ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_OAUTH_REDIRECT_URI")
    require(all(isinstance(config.get(key), str) and config[key] for key in required), "The app owner needs to finish Google connection setup.")
    redirect = config["GOOGLE_OAUTH_REDIRECT_URI"]
    parsed = urlsplit(redirect)
    require((parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"))
            and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment,
            "Configure an HTTPS Google callback URL, or localhost for local development.")
    return {"web": {"client_id": config["GOOGLE_OAUTH_CLIENT_ID"],
                    "client_secret": config["GOOGLE_OAUTH_CLIENT_SECRET"],
                    "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [redirect]}}


class OAuthBroker:
    def __init__(self, clock=time.monotonic):
        self.pending = {}
        self.connections = {}
        self.clock = clock
        self.lock = threading.RLock()

    def begin(self, config, factory=None):
        from google_auth_oauthlib.flow import Flow
        client = web_client(config)
        state = secrets.token_urlsafe(32)
        flow = (factory or Flow.from_client_config)(client, scopes=SCOPES, state=state,
                                                     autogenerate_code_verifier=True)
        flow.redirect_uri = config["GOOGLE_OAUTH_REDIRECT_URI"]
        url, returned_state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
        require(hmac.compare_digest(state, returned_state), "Google connection could not start.")
        with self.lock:
            self.pending = {key: value for key, value in self.pending.items()
                            if self.clock() - value["created"] < LIFETIME_SECONDS}
            require(len(self.pending) < 100, "Too many Google connections are pending. Try again shortly.")
            self.pending[state] = {"owner": oauth_owner(config), "created": self.clock(),
                                   "flow": flow, "status": "waiting", "credentials": None}
        return state, url

    def complete(self, state, code=None, denied=False):
        with self.lock:
            value = self.pending.get(state)
            require(value and self.clock() - value["created"] < LIFETIME_SECONDS
                    and value["status"] == "waiting", "This Google connection expired or was already used. Start again in the editor.")
            value["status"] = "exchanging"
        try:
            require(not denied and code, "Google Drive permission was not granted.")
            value["flow"].fetch_token(code=code)
            credentials = value["flow"].credentials
            require(credentials.refresh_token, "Google did not grant offline access. Connect again and allow access.")
            info = {"client_id": credentials.client_id, "client_secret": credentials.client_secret,
                    "refresh_token": credentials.refresh_token, "token_uri": "https://oauth2.googleapis.com/token"}
        except Exception:
            with self.lock:
                value.update(status="failed", flow=None, credentials=None)
            raise PlanError("Google Drive could not connect. Return to the editor and try again.") from None
        with self.lock:
            value.update(status="ready", flow=None, credentials=info)

    def take(self, state, config):
        with self.lock:
            value = self.pending.get(state)
            if not value or self.clock() - value["created"] >= LIFETIME_SECONDS:
                self.pending.pop(state, None)
                raise PlanError("The connection expired. Connect Google Drive again.")
            require(hmac.compare_digest(value["owner"], oauth_owner(config)), "This connection belongs to another workspace session.")
            if value["status"] == "failed":
                self.pending.pop(state)
                raise PlanError("Google Drive permission was not completed. Connect again.")
            if value["status"] != "ready":
                return None
            credentials = copy.deepcopy(value["credentials"])
            self.pending.pop(state)
            self.connections[oauth_owner(config)] = {"credentials": copy.deepcopy(credentials), "folder": None}
            return credentials

    def cancel(self, state, config):
        with self.lock:
            value = self.pending.get(state)
            if value and hmac.compare_digest(value["owner"], oauth_owner(config)):
                self.pending.pop(state)

    def connection(self, config):
        with self.lock:
            return copy.deepcopy(self.connections.get(oauth_owner(config)))

    def remember_folder(self, config, credentials, folder):
        with self.lock:
            self.connections[oauth_owner(config)] = {"credentials": copy.deepcopy(credentials), "folder": folder}
