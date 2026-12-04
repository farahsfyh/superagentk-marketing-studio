import os
import secrets
import unittest
from unittest.mock import patch

EDITOR_SCRIPT = "from editor.app import main\nmain()\n"

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None


@unittest.skipUnless(AppTest, "Install Streamlit to run the UI tests.")
class EditorUITests(unittest.TestCase):
    def test_unconfigured_editor_explains_setup(self):
        from editor.app import REQUIRED
        from pathlib import Path
        entrypoint = str(Path(__file__).resolve().parents[2] / "SuperAgentK Streamlit GitHub files/streamlit_app.py")
        with patch.dict(os.environ, {"EDITOR_UI_ENABLED": "true"}), patch("editor.app.settings", return_value={key: "" for key in REQUIRED}):
            app = AppTest.from_string(EDITOR_SCRIPT, default_timeout=30).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.title[0].value, "Set up Video Editor")

    def test_private_workspace_pages_and_version_navigation(self):
        from pathlib import Path
        from test_drive import DriveSessionTests
        case = DriveSessionTests()
        case.setUp()
        session = case.session
        session.preview(case.plan())
        config = {"EDITOR_WORKSPACE_ID": "test",
                  "GOOGLE_DRIVE_FOLDER_ID": "12345678900", "GOOGLE_DRIVE_OAUTH": {"configured": True}}
        entrypoint = str(Path(__file__).resolve().parents[2] / "SuperAgentK Streamlit GitHub files/streamlit_app.py")
        with patch.dict(os.environ, {"EDITOR_UI_ENABLED": "true"}), patch("editor.app.settings", return_value=config), patch("editor.app.EditorSession", return_value=session):
            app = AppTest.from_string(EDITOR_SCRIPT, default_timeout=30).run()
            self.assertEqual(app.title[0].value, "Footage and style files")
            self.assertFalse(app.exception)
            for page in ("Build the edit", "Library", "Usage"):
                app.radio(key="editor_navigation").set_value(page).run()
                self.assertFalse(app.exception)
                self.assertFalse(app.error)
                self.assertEqual(app.title[0].value, page)
            app.radio(key="editor_navigation").set_value("Library").run()
            next(button for button in app.button if button.label == "Revise this version").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.title[0].value, "Build the edit")

@unittest.skipUnless(AppTest, "Install Streamlit to run the UI tests.")
class GoogleConnectUITests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from test_oauth import config, FakeFlow
        from editor.oauth import OAuthBroker
        self.config = config()
        self.config.update(GOOGLE_DRIVE_OAUTH="", GOOGLE_DRIVE_FOLDER_ID="")
        self.entrypoint = str(Path(__file__).resolve().parents[2] / "SuperAgentK Streamlit GitHub files/streamlit_app.py")
        self.broker = OAuthBroker()
        self.factory = lambda client, **options: FakeFlow(client, **options)
        self.begin = self.broker.begin

    def test_google_handoff_then_folder_link_without_token_copying(self):
        from test_drive import MemoryDrive
        from editor.service import EditorSession
        self.broker.begin = lambda settings: self.begin(settings, self.factory)
        session = EditorSession({"EDITOR_WORKSPACE_ID": "test"}, MemoryDrive())
        with patch.dict(os.environ, {"EDITOR_UI_ENABLED": "true"}), patch("editor.app.settings", side_effect=lambda: dict(self.config)), patch("editor.app.oauth_broker", return_value=self.broker), patch("editor.app.EditorSession", return_value=session):
            app = AppTest.from_string(EDITOR_SCRIPT, default_timeout=30).run()
            self.assertEqual(app.title[0].value, "Connect Google Drive")
            self.assertFalse(app.exception)
            state = next(iter(self.broker.pending))
            self.broker.complete(state, code=secrets.token_urlsafe(16))
            app.run()
            self.assertEqual(app.title[0].value, "Choose your Drive folder")
            self.assertFalse(app.exception)
            app.text_input[0].set_value("https://drive.google.com/drive/folders/12345678900")
            next(b for b in app.button if b.label == "Use this folder").click().run()
            self.assertEqual(app.title[0].value, "Footage and style files")
            self.assertFalse(app.exception)

    def test_callback_does_not_adopt_credentials_in_callback_tab(self):
        self.broker.begin = lambda settings: self.begin(settings, self.factory)
        state, _ = self.broker.begin(self.config)
        with patch.dict(os.environ, {"EDITOR_UI_ENABLED": "true"}), patch("editor.app.settings", side_effect=lambda: dict(self.config)), patch("editor.app.oauth_broker", return_value=self.broker):
            app = AppTest.from_string(EDITOR_SCRIPT, default_timeout=30)
            app.query_params["state"] = state
            app.query_params["code"] = secrets.token_urlsafe(16)
            app.run()
            self.assertFalse(app.exception)
            self.assertTrue(app.success)
            self.assertNotIn("code", app.query_params)
            self.assertIsNotNone(self.broker.take(state, self.config))


@unittest.skipUnless(AppTest, "Install Streamlit to run the entrypoint check.")
class ReviewEntrypointTests(unittest.TestCase):
    def test_review_uses_the_studio_without_legacy_services(self):
        from pathlib import Path
        from types import SimpleNamespace
        entrypoint=str(Path(__file__).resolve().parents[2]/"SuperAgentK Streamlit GitHub files/streamlit_app.py")
        session=SimpleNamespace(media=lambda publish: ({},{}))
        with patch("editor.streamlit_preview.get_session",return_value=session), patch("editor.streamlit_preview.declare_component",return_value=lambda **kwargs:None), patch("editor.app.settings") as settings, patch("editor.app.EditorSession") as legacy:
            app=AppTest.from_file(entrypoint,default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Publishing is simulated" in item.value for item in app.caption))
        settings.assert_not_called()
        legacy.assert_not_called()
