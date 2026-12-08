"""Real-media preprocessing for source templates; no generated people or UI."""

import json, math, os, subprocess, re
from pathlib import Path
from PIL import Image, ImageOps, ImageFilter
from .plan import require
from .source_inputs import ocr_image
from .render import probe


def command(args):
    result = subprocess.run(
        [os.environ.get("FFMPEG", "ffmpeg"), "-y", "-v", "error", *map(str, args)],
        capture_output=True,
        timeout=600,
    )
    require(result.returncode == 0, "The source media could not be prepared.")


def screen_frames(path, root, auto_blur=True):
    import cv2, numpy as np

    root.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        frames = [image]
    else:
        capture = cv2.VideoCapture(str(path))
        fps = capture.get(cv2.CAP_PROP_FPS) or 30
        candidates = []
        last = None
        # Pick a low-motion window, preferring clear stills rather than scrolling tables.
        for index in range(
            min(int(capture.get(cv2.CAP_PROP_FRAME_COUNT)), int(fps * 60))
        ):
            ok, frame = capture.read()
            if not ok:
                break
            if index % max(1, int(fps / 2)):
                continue
            gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90))
            difference = (
                float(np.abs(gray.astype(float) - last.astype(float)).mean())
                if last is not None
                else 100
            )
            candidates.append((difference, index))
            last = gray
        require(candidates, "This recording has no readable frames.")
        start = min(candidates)[1] / fps
        capture.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
        frames = []
        for index in range(138):
            capture.set(cv2.CAP_PROP_POS_MSEC, (start + index / 30) * 1000)
            ok, frame = capture.read()
            if not ok:
                break
            frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        capture.release()
    require(frames, "Add a readable screenshot or recording.")
    audit = []
    for index, image in enumerate(frames):
        image.thumbnail((1100, 1800))
        if auto_blur:
            temp = root / "ocr.jpg"
            image.save(temp, quality=92)
            try:
                boxes = ocr_image(temp)
            except (ValueError, RuntimeError):
                boxes = []
            # All recognised text is masked: person names cannot be reliably inferred
            # from labels alone. If OCR fails, mask the whole frame (fail closed).
            if not boxes:
                boxes = [
                    {
                        "text": "OCR unavailable: whole-frame protection",
                        "box": [0, 0, *image.size],
                    }
                ]
            from PIL import ImageDraw

            draw = ImageDraw.Draw(image)
            for row in boxes:
                x0, y0, x1, y1 = row["box"]
                box = (
                    max(0, int(x0) - 8),
                    max(0, int(y0) - 6),
                    min(image.width, int(x1) + 8),
                    min(image.height, int(y1) + 6),
                )
                draw.rectangle(box, fill="#52616c")
            image.save(temp, quality=92)
            try:
                remaining = ocr_image(temp)
            except (ValueError, RuntimeError):
                remaining = [True]
            if remaining:
                # Uncertain residual text must not leak through the privacy option.
                draw.rectangle((0, 0, image.width, image.height), fill="#52616c")
            audit.append(
                {
                    "frame": index + 1,
                    "masked_boxes": [r["box"] for r in boxes],
                    "residual_text": False,
                    "whole_frame_fallback": bool(remaining),
                }
            )
        image.save(root / f"{index+1:05d}.jpg", quality=92)
    n = len(frames)
    if n == 1:
        # A still uses the same real image throughout, with no synthetic UI frames.
        for index in range(2, 31):
            (root / f"{index:05d}.jpg").write_bytes((root / "00001.jpg").read_bytes())
        n = 30
    (root / "privacy-audit.json").write_text(json.dumps(audit))
    return {
        "frames": root.resolve().as_uri(),
        "n": n,
        "w": image.width,
        "h": image.height,
        "privacy_mode": "all-text-masked" if auto_blur else "off",
    }


from .transcription import word_transcript


def remix(path, root, language, length, cut_pace="punchy"):
    import cv2

    root.mkdir(parents=True, exist_ok=True)
    words = word_transcript(path, language)
    (root / "source-words.json").write_text(json.dumps(words), encoding="utf-8")
    duration = probe(path)["duration"]
    target = int(length[:-1])
    silence = subprocess.run(
        [
            os.environ.get("FFMPEG", "ffmpeg"),
            "-hide_banner",
            "-i",
            str(path),
            "-af",
            "silencedetect=noise=-35dB:d=0.08",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    silence_starts = [
        float(v) for v in re.findall(r"silence_start: ([0-9.]+)", silence.stderr)
    ]
    fillers = {"uh", "um", "erm", "er", "uhm", "hmm"}
    phrases = []
    current = []
    last_token = ""
    last_removed_end = 0
    for word in words:
        normalized = word["w"].lower().strip(".,!?")
        if normalized in fillers or normalized == last_token:
            if current:
                current[-1]["cut_end"] = max(
                    current[-1]["end"] + 0.03, word["t"] - 0.02
                )
                phrases.append(current)
                current = []
            last_removed_end = word["end"]
            continue
        if not current and last_removed_end:
            word["cut_start"] = last_removed_end
            last_removed_end = 0
        last_token = normalized
        if current and (
            word["t"] - current[-1]["end"] > 0.5
            or word["end"] - current[0]["t"] > (4 if cut_pace == "punchy" else 7)
        ):
            phrases.append(current)
            current = []
        current.append(word)
        if word["w"].endswith((".", "!", "?", "。", "！", "？")):
            phrases.append(current)
            current = []
    if current:
        phrases.append(current)
    output_words = []
    segments = []
    cuts = []
    cursor = 0
    previous_end = 0
    detector = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    capture = cv2.VideoCapture(str(path))
    source_w = capture.get(cv2.CAP_PROP_FRAME_WIDTH)
    source_h = capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
    for index, phrase in enumerate(phrases):
        if cursor >= target:
            break
        start = max(
            previous_end,
            phrase[0].get("cut_start", 0),
            math.floor(max(0, phrase[0]["t"] - 0.06) * 30) / 30,
        )
        end = min(
            duration,
            phrase[-1].get("cut_end", duration),
            math.ceil((phrase[-1]["end"] + 0.08) * 30) / 30,
        )
        # Finish in a measured quiet window, bounded by the next spoken word.
        next_word = next(
            (w["t"] for w in words if w["t"] >= phrase[-1]["end"] + 0.01), duration
        )
        quiet = next(
            (
                t
                for t in silence_starts
                if phrase[-1]["end"] <= t <= phrase[-1]["end"] + 0.7
            ),
            None,
        )
        if quiet is not None:
            end = min(
                duration,
                next_word,
                phrase[-1].get("cut_end", duration),
                math.ceil((quiet + 0.04) * 30) / 30,
            )
        # Keep an entire phrase even when it crosses the selected target length.
        if end <= start:
            continue
        d = end - start
        cut = root / f"cut-{index:03d}.mp4"
        command(
            [
                "-ss",
                start,
                "-i",
                path,
                "-t",
                d,
                "-vf",
                "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2",
                "-af",
                f"afade=t=in:d=0.03,afade=t=out:st={max(0,d-.03)}:d=0.03",
                "-r",
                "30",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "19",
                "-c:a",
                "aac",
                cut,
            ]
        )
        found = []
        for fraction in (0.5, 0.2, 0.8, 0.05, 0.95):
            capture.set(cv2.CAP_PROP_POS_MSEC, (start + d * fraction) * 1000)
            ok, frame = capture.read()
            if not ok:
                continue
            gray = cv2.equalizeHist(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
            found = detector.detectMultiScale(gray, 1.05, 3, minSize=(30, 30))
            if len(found):
                break
        require(
            len(found) > 0,
            "A face could not be located in a speech cut. Use a clear single-speaker recording.",
        )
        x, y, w, h = max(found, key=lambda r: r[2] * r[3])
        scale = min(1080 / source_w, 1920 / source_h)
        face = [
            (x + w / 2) * scale + (1080 - source_w * scale) / 2,
            (y + h / 2) * scale + (1920 - source_h * scale) / 2,
        ]
        segments.append(
            {
                "t0": round(cursor, 4),
                "d": round(d, 4),
                "face": face,
                "faceBox": [float(w * scale), float(h * scale)],
                "zoom": "punch" if index % 2 == 0 else "wide",
            }
        )
        output_words.extend(
            {
                "w": w["w"],
                "t": round(cursor + w["t"] - start, 3),
                "end": round(cursor + w["end"] - start, 3),
            }
            for w in phrase
        )
        cuts.append(cut)
        cursor += d
        previous_end = end
    capture.release()
    require(cuts, "No complete speech phrases were found.")
    listing = root / "concat.txt"
    listing.write_text("".join("file '" + p.name + "'\n" for p in cuts))
    movie = root / "speech.mp4"
    command(["-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", movie])
    # Re-align captions to the encoded edit, including AAC/container offsets.
    aligned_words = word_transcript(movie, language)
    require(
        aligned_words,
        "The edited speech could not be transcribed. Use a clearer recording.",
    )
    (root / "edited-words.json").write_text(json.dumps(aligned_words), encoding="utf-8")
    output_words = aligned_words
    frames = root / "frames"
    frames.mkdir(exist_ok=True)
    command(["-i", movie, "-q:v", "3", frames / "%05d.jpg"])
    return {
        "frames": frames.resolve().as_uri(),
        "n": len(list(frames.glob("*.jpg"))),
        "segments": segments,
        "words": output_words,
        "captionWords": 3,
    }, [{"file": str(movie.resolve()), "t0": 0, "dur": cursor, "gain": 1}]
