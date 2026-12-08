"""Render a local artifact to guard dynamic media against logo fallback regressions."""

import asyncio, json, tempfile, unittest
from pathlib import Path
from PIL import Image
from editor.source_templates import ROOT


class SourceEngineTests(unittest.TestCase):
    def test_missing_logo_preserves_dynamic_footage(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            self.skipTest("Playwright is not installed")

        async def check():
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                Image.new("RGB", (1080, 1920), "#789abc").save(root / "00001.jpg")
                cfg = {
                    "template": "talking-head-remix",
                    "production": True,
                    "size": "9:16",
                    "pace": "upbeat",
                    "style": "flat",
                    "lang": "en",
                    "brand": {"name": "Test", "logo": ""},
                    "content": {
                        "frames": root.as_uri(),
                        "n": 1,
                        "segments": [
                            {"t0": 0, "d": 2, "face": [540, 600], "zoom": "wide"}
                        ],
                        "words": [{"w": "Hello", "t": 0, "end": 1}],
                        "captionWords": 3,
                        "hook": "Hello",
                        "who": {"name": "", "role": ""},
                        "pops": [],
                        "cta": {"head": "Learn more", "sub": "", "url": ""},
                    },
                }
                async with async_playwright() as p:
                    try:
                        browser = await p.chromium.launch(
                            args=["--allow-file-access-from-files"]
                        )
                    except Exception as error:
                        if "Executable doesn't exist" in str(error):
                            self.skipTest(
                                "Install Playwright Chromium for artifact rendering"
                            )
                        raise
                    page = await browser.new_page(
                        viewport={"width": 1080, "height": 1920}
                    )
                    await page.add_init_script("window.CFG=" + json.dumps(cfg))
                    await page.goto(
                        (
                            ROOT / "templates/05-talking-head-remix/template.html"
                        ).as_uri()
                    )
                    await page.evaluate("ready()")
                    await page.evaluate("render(.5)")
                    await page.evaluate("STUDIO.settle()")
                    self.assertEqual(
                        await page.evaluate(
                            'document.querySelector("#vid img").naturalWidth'
                        ),
                        1080,
                    )
                    await browser.close()

        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
