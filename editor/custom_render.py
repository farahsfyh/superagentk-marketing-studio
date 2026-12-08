"""Isolated composition renderer: loopback-only, allowlisted files, no network."""

import asyncio, importlib.util, io, json, math, mimetypes, os, re, subprocess, sys
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import unquote, urlsplit
from PIL import Image
from playwright.async_api import async_playwright
from .custom_engine.qa import CHECK
from .source_templates import ROOT

CSP = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"


def allowed_path(path, job):
    path = unquote(urlsplit(path).path)
    if path.startswith("/engine/"):
        base = ROOT / "engine"
        relative = path[len("/engine/") :]
    elif path.startswith("/assets/"):
        base = ROOT / "assets"
        relative = path[len("/assets/") :]
    elif path.startswith("/templates/job/"):
        base = job
        relative = path[len("/templates/job/") :]
    else:
        return None
    target = (base / relative).resolve()
    if (
        not target.is_relative_to(base.resolve())
        or target.suffix.lower()
        not in (
            ".html",
            ".js",
            ".css",
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
            ".ttf",
            ".woff",
            ".woff2",
            ".mp4",
            ".wav",
            ".mp3",
            ".m4a",
            ".ogg",
        )
        or not target.is_file()
    ):
        return None
    return target


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        target = allowed_path(self.path, self.server.job)
        if not target:
            self.send_error(404)
            return
        body = target.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            mimetypes.guess_type(target)[0] or "application/octet-stream",
        )
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


async def run(job, cfg, out, render=True):
    job = Path(job).resolve()
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.job = job
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    report = {"issues": [], "blocked_requests": []}
    shots = []
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                args=["--disable-background-networking", "--dns-prefetch-disable"],
                chromium_sandbox=True,
            )
            w, h = {
                "9:16": (1080, 1920),
                "1:1": (1080, 1080),
                "4:5": (1080, 1350),
                "16:9": (1920, 1080),
            }[cfg["size"]]
            context = await browser.new_context(
                viewport={"width": w, "height": h},
                service_workers="block",
                accept_downloads=False,
            )

            async def guard(route):
                url = route.request.url
                if url.startswith(origin + "/") and allowed_path(
                    urlsplit(url).path, job
                ):
                    await route.continue_()
                elif url == origin + "/favicon.ico":
                    await route.fulfill(status=204)
                elif url.startswith("data:"):
                    await route.continue_()
                else:
                    report["blocked_requests"].append(urlsplit(url).scheme + ":blocked")
                    await route.abort()

            await context.route("**/*", guard)
            await context.add_init_script(
                """for(const name of ['RTCPeerConnection','webkitRTCPeerConnection','WebTransport','WebSocket','EventSource']){try{Object.defineProperty(window,name,{value:undefined,writable:false,configurable:false});}catch(e){}}"""
            )
            if hasattr(context, "route_web_socket"):
                await context.route_web_socket("**/*", lambda socket: socket.close())
            page = await context.new_page()
            page.set_default_timeout(20000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)[:300]))
            await page.add_init_script(
                "window.CFG=" + json.dumps(cfg, ensure_ascii=False) + ";"
            )
            await page.goto(origin + "/templates/job/template.html")
            await page.evaluate("ready()")
            total = await page.evaluate("TOTAL")
            if (
                not isinstance(total, (int, float))
                or not math.isfinite(total)
                or not 1 <= total <= 125
            ):
                raise ValueError(
                    "Composition duration must be between 1 and 125 seconds."
                )
            if cfg.get("audio"):
                count = await page.evaluate("SCENES.length")
                if count != len(cfg["content"]["scenes"]):
                    raise ValueError(
                        "Speech scene ordering does not match the approved content."
                    )
            mspec = await page.evaluate("MUSIC")
            sfx = await page.evaluate("SFX")
            for index in range(math.ceil(total * 2)):
                t = index * 0.5
                issues = await page.evaluate(CHECK, t)
                await page.evaluate("STUDIO.settle()")
                report["issues"].extend(issues)
                if index % 2 == 0:
                    shots.append(await page.screenshot(type="jpeg", quality=65))
                missing = await page.evaluate(
                    "[...document.querySelectorAll('#stage img')].filter(e=>getComputedStyle(e).display!=='none'&&e.getAttribute('src')&&!e.naturalWidth).length"
                )
                if missing:
                    report["issues"].append({"issue": "missing-media", "t": t})
                if cfg.get("approved_text"):
                    texts = await page.evaluate(
                        "[...document.querySelectorAll('#stage *')].filter(e=>!e.children.length&&getComputedStyle(e).display!=='none'&&Number(getComputedStyle(e).opacity)>.5).map(e=>e.textContent.trim()).filter(Boolean)"
                    )
                    normalize = (
                        lambda value: re.sub(r"\s+", " ", value).strip().casefold()
                    )
                    approved = normalize(cfg["approved_text"])
                    for text in texts:
                        if normalize(text) not in approved and not re.fullmatch(
                            r"[\d\s/·]+", text
                        ):
                            report["issues"].append(
                                {"issue": "unapproved-copy", "t": t, "txt": text[:120]}
                            )
            report["issues"].extend(
                {"issue": "script-error", "detail": error} for error in errors
            )
            if report["blocked_requests"]:
                report["issues"].append(
                    {
                        "issue": "blocked-resource",
                        "detail": "Composition tried to load an unapproved resource.",
                    }
                )
            if shots:
                tw = 180
                th = round(tw * h / w)
                cols = min(8, len(shots))
                sheet = Image.new(
                    "RGB", (tw * cols, th * math.ceil(len(shots) / cols)), "#e6ede8"
                )
                for i, data in enumerate(shots):
                    sheet.paste(
                        Image.open(io.BytesIO(data)).resize((tw, th)),
                        (i % cols * tw, i // cols * th),
                    )
                sheet.save(out.parent / "qa.jpg", quality=85)
            (out.parent / "qa.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            if report["issues"] or not render:
                await browser.close()
                return report
            spec = importlib.util.spec_from_file_location(
                "studio_custom_rec", ROOT / "engine/rec.py"
            )
            rec = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(rec)
            target = str(out)
            tmp = target + ".silent.mp4"
            nfr = round(total * 30)
            ff = subprocess.Popen(
                [
                    rec.FFMPEG,
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "image2pipe",
                    "-framerate",
                    "30",
                    "-c:v",
                    "mjpeg",
                    "-i",
                    "-",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    tmp,
                ],
                stdin=subprocess.PIPE,
            )
            try:
                for frame in range(nfr):
                    await page.evaluate("(t)=>render(t)", frame / 30)
                    await page.evaluate("STUDIO.settle()")
                    ff.stdin.write(await page.screenshot(type="jpeg", quality=92))
                    if frame % 15 == 0:
                        print("PROGRESS", frame, nfr, flush=True)
            finally:
                ff.stdin.close()
            if ff.wait():
                raise ValueError("Composition encoding failed.")
            await browser.close()
            audio = target + ".wav"
            rec.build_audio(cfg, mspec, sfx, total, audio)
            tail = mspec.get("tail", 2.5)
            subprocess.run(
                [
                    rec.FFMPEG,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    tmp,
                    "-i",
                    audio,
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    "-vf",
                    f"tpad=stop_mode=clone:stop_duration={tail},fade=t=out:st={total+tail-.7}:duration=0.7",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-af",
                    "aresample=192000,alimiter=limit=0.65:attack=1:release=50:level=false,aresample=48000",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    target,
                ],
                check=True,
            )
            rec.finalize_audio(target)
            print("PROGRESS", nfr, nfr, flush=True)
            return report
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    cfg = json.loads((root / "render.json").read_text(encoding="utf-8"))
    result = asyncio.run(run(root, cfg, sys.argv[2], render="--check" not in sys.argv))
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(bool(result["issues"]))
