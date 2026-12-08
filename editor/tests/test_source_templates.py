import copy, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from editor.source_templates import catalog, chips_for, migrate
from editor.source_content import defaults, validate_content, make_captions
from editor.source_inputs import fetch_public
from editor.local import Demo


class SourceTemplateTests(unittest.TestCase):
    def test_catalog_and_defaults(self):
        rows = catalog()
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0]["id"], "story-from-website")
        self.assertEqual(rows[-1]["id"], "recap-story-arc")
        for row in rows:
            self.assertEqual(chips_for(row["id"], row["defaults"]), row["defaults"])
            self.assertNotIn("prompt", row)

    def test_invalid_chip_rejected(self):
        with self.assertRaises(ValueError):
            chips_for("quiz-drop", {"style": "arbitrary"})

    def test_migration_preserves_existing_projects(self):
        state = {
            "projects": {"old": {"template": "countdown"}},
            "content_items": {"old": {"brand_snapshot": {"name": "Original"}}},
        }
        before = copy.deepcopy(state)
        migrate(state)
        migrate(state)
        self.assertEqual(state["projects"], before["projects"])
        self.assertEqual(state["content_items"], before["content_items"])
        self.assertEqual(
            state["template_migrations"]["countdown"]["ending"], "upcoming event"
        )

    def test_private_url_never_connects(self):
        with patch(
            "socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 80))]
        ), patch("http.client.HTTPConnection") as conn:
            with self.assertRaises(ValueError):
                fetch_public("http://example.com/")
            conn.assert_not_called()

    def test_numeric_claims_must_be_sourced(self):
        evidence = [{"source": "Input", "text": "24 workshops"}]
        media = {"photos": []}
        content = defaults("numbers-that-hit", {}, evidence, media)
        validate_content(content, content, evidence, set())
        bad = copy.deepcopy(content)
        bad["hook"]["value"] = 999
        with self.assertRaises(ValueError):
            validate_content(bad, content, evidence, set())

    def test_quiz_answers_need_verbatim_evidence(self):
        evidence = [{"source": "Input", "text": "Use a wire rack"}]
        content = defaults("quiz-drop", {}, evidence, {})
        validate_content(content, content, evidence, set())
        bad = copy.deepcopy(content)
        bad["questions"][0]["source_quote"] = "invented claim"
        with self.assertRaises(ValueError):
            validate_content(bad, content, evidence, set())

    def test_rerender_cannot_load_unregistered_media(self):
        evidence = [{"source": "Input", "text": "Photo"}]
        content = {"open": {"photo": "file:///allowed.jpg"}}
        bad = {"open": {"photo": "file:///private.txt"}}
        with self.assertRaises(ValueError):
            validate_content(bad, content, evidence, {"file:///allowed.jpg"})

    def test_caption_limit_and_client_footer(self):
        profile = {"business_name": "Other brand", "default_cta": "Visit us"}
        cfg = {"template": "document-to-explainer", "content": {}}
        captions = make_captions(
            profile, cfg, [{"source": "Input", "text": "word " * 200}]
        )
        self.assertLessEqual(len(captions["caption_short"]), 280)
        self.assertNotIn("HRDC", captions["caption_long"])

    def test_document_steps_are_not_silently_truncated(self):
        content = defaults(
            "document-to-explainer",
            {},
            [
                {
                    "source": "Input",
                    "text": "Keep the emergency exit clear and report hazards immediately.",
                }
            ],
            {"photos": []},
        )
        self.assertEqual(
            content["steps"][0]["line"],
            "Keep the emergency exit clear and report hazards immediately.",
        )
        with self.assertRaisesRegex(ValueError, "more than 20 steps"):
            defaults(
                "document-to-explainer",
                {},
                [
                    {
                        "source": "Input",
                        "text": "\n".join("Step " + str(i) for i in range(21)),
                    }
                ],
                {"photos": []},
            )

    def test_privacy_masks_whole_frame_when_encoded_text_remains(self):
        from PIL import Image
        from editor.source_preprocess import screen_frames

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "screen.png"
            Image.new("RGB", (100, 80), "white").save(source)
            with patch(
                "editor.source_preprocess.ocr_image",
                side_effect=[
                    [{"text": "private", "box": [10, 10, 40, 20]}],
                    [{"text": "residual", "box": [50, 30, 80, 45]}],
                ],
            ):
                result = screen_frames(source, root / "frames", True)
            self.assertEqual(result["n"], 30)
            with Image.open(root / "frames/00001.jpg") as image:
                self.assertEqual(len(image.getcolors()), 1)

    def test_missing_required_input_is_one_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            demo = Demo(Path(directory))
            kit = demo.save_brand_profile(
                {"profile": {"business_name": "Test", "languages": ["en"]}}
            )
            try:
                with self.assertRaisesRegex(ValueError, "Add your website link"):
                    demo.source_content.request(
                        {
                            "template": "story-from-website",
                            "workspace_id": kit["id"],
                            "source_text": "",
                            "asset_keys": [],
                        }
                    )
            finally:
                demo.pool.shutdown()
                demo.transcription_pool.shutdown()


if __name__ == "__main__":
    unittest.main()
