import copy, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from editor.local import Demo
from editor.custom_studio import blank, validate_composition
from editor.custom_render import allowed_path


class CustomStudioTests(unittest.TestCase):
    def test_prompt_approval_stops_before_composition(self):
        with tempfile.TemporaryDirectory() as directory:
            demo = Demo(directory)
            try:
                workspace = demo.save_brand_profile(
                    {"profile": {"business_name": "Sample brand", "languages": ["en"]}}
                )["id"]
                with patch.object(demo.pool, "submit"):
                    row = demo.custom_studio.request(
                        {
                            "workspace_id": workspace,
                            "prompt": "Show our brand name.",
                            "context": {"brand": "Sample brand"},
                            "media": [],
                        }
                    )
                demo.custom_studio.prepare(demo.state["content_items"][row["id"]])
                item = demo.state["content_items"][row["id"]]
                self.assertEqual(item["progress"], "awaiting_approval")
                self.assertIn("[+]", item["enhanced_prompt"])
                self.assertFalse(demo.state["jobs"])
                with patch.object(demo.pool, "submit") as submit:
                    demo.custom_studio.request(
                        {
                            "action": "render",
                            "id": item["id"],
                            "enhanced_prompt": item["enhanced_prompt"],
                        }
                    )
                    self.assertEqual(item["stage"], "Composing")
                    submit.assert_called_once()
            finally:
                demo.pool.shutdown()
                demo.transcription_pool.shutdown()

    def test_composition_cannot_use_other_files_or_new_copy(self):
        result = {
            "html": "<html>" + (" " * 120) + "CFG.content; finalize()</html>",
            "scenes": [{"title": "A real title", "text": "", "img": "media/photo.png"}],
            "pace": "chill",
            "music": "lofi",
        }
        validate_composition(result, "A real title", {"media/photo.png"})
        bad = copy.deepcopy(result)
        bad["scenes"][0]["img"] = "file:///private.txt"
        with self.assertRaises(ValueError):
            validate_composition(bad, "A real title", {"media/photo.png"})
        bad = copy.deepcopy(result)
        bad["scenes"][0]["title"] = "Invented claim"
        with self.assertRaises(ValueError):
            validate_composition(bad, "A real title", {"media/photo.png"})

    def test_claims_remain_grounded_after_prompt_edits(self):
        result = {
            "html": "<html>" + (" " * 120) + "CFG.content; finalize()</html>",
            "scenes": [{"title": "Save 99%", "text": "", "img": ""}],
            "pace": "chill",
            "music": "lofi",
        }
        with self.assertRaises(ValueError):
            validate_composition(result, "Save 99%", set(), "Source offer is 10%")

    def test_sandbox_rejects_traversal_and_external_files(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(
                allowed_path("/templates/job/../../private.txt", Path(directory))
            )
            self.assertIsNone(allowed_path("/other/private.png", Path(directory)))
            self.assertIsNone(
                allowed_path("/templates/job/render.json", Path(directory))
            )

    def test_saved_schema_clears_client_copy_and_paths(self):
        self.assertEqual(
            blank({"scenes": [{"title": "Client offer", "img": "media/client.png"}]}),
            {"scenes": [{"title": "", "img": ""}]},
        )


if __name__ == "__main__":
    unittest.main()
