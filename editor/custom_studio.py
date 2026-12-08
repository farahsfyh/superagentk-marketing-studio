"""Additive, approval-first custom compositions; built-ins and engine stay read-only."""

import copy, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from uuid import uuid4
from PIL import Image, ImageOps
from providers.llm import Selection
from providers.vision import describe, image_payload
from .plan import require, PlanError
from .source_templates import ROOT, brand_object
from .source_inputs import document_text, ocr_image, extract
from .source_preprocess import command, screen_frames, remix
from .source_content import schema, make_captions, numeric, strings
from .transcription import word_transcript
from .render import probe
from .content import timestamp, ACTIVE

HERE = Path(__file__).parent / "custom_engine"
ROLES = (
    "product",
    "photo",
    "screen recording",
    "talking head",
    "document",
    "logo",
    "music",
    "reference",
)


def migrate(state):
    require(
        state.get("custom_version", 0) in (0, 1),
        "Unsupported custom composition version.",
    )
    state.setdefault("custom_version", 1)
    state.setdefault("custom_templates", {})


def plain(value, limit):
    require(
        isinstance(value, str)
        and len(value) <= limit
        and "<" not in value
        and ">" not in value,
        "Use plain text within the field limit.",
    )
    return value.strip()


def validate_composition(result, approved, allowed, facts=None):
    require(
        isinstance(result, dict) and set(result) == {"html", "scenes", "pace", "music"},
        "Return the composition HTML, scenes, pace and music.",
    )
    require(
        isinstance(result["html"], str) and 100 < len(result["html"]) < 100000,
        "Composition HTML is missing or too large.",
    )
    require(
        "finalize()" in result["html"] and "CFG.content" in result["html"],
        "Use the shared scene engine and content fields.",
    )
    require(
        not re.search(
            r"<(?:iframe|object|embed|base)\b|\b(?:eval|Function|importScripts)\s*\(|\bcontent\s*:",
            result["html"],
            re.I,
        ),
        "Unsupported composition code.",
    )
    require(
        result["pace"] in ("chill", "upbeat", "hype")
        and result["music"] in ("house", "lofi", "quirky"),
        "Choose a supported soundtrack and pace.",
    )
    require(
        isinstance(result["scenes"], list) and 1 <= len(result["scenes"]) <= 30,
        "Use one to thirty scenes.",
    )
    normalized = lambda s: re.sub(r"\s+", " ", s).strip().casefold()
    brief = normalized(approved)
    for row in result["scenes"]:
        require(
            isinstance(row, dict) and set(row) == {"title", "text", "img"},
            "Keep title, text and media fields for every scene.",
        )
        require(
            any(row[k] for k in ("title", "text", "img")),
            "Each scene needs approved text or real media.",
        )
        require(
            row["img"] in allowed or not row["img"], "Use only prepared project media."
        )
        for key in ("title", "text"):
            value = plain(row[key], 1600)
            require(
                not value or normalized(value) in brief,
                "On-screen copy must appear in the approved enhanced prompt.",
            )
            if facts is not None:
                supported = {n.replace(",", "") for n in numeric(facts)}
                require(
                    all(n.replace(",", "") in supported for n in numeric(value)),
                    "A numeric claim is absent from the source facts.",
                )
                if re.search(
                    r"\b(?:cure|prevent|heal|healthier|healthy|guaranteed?|minutes?|hours?)\b",
                    value,
                    re.I,
                ):
                    require(
                        normalized(value) in normalized(facts),
                        "Health, guarantee and time claims must match the source facts.",
                    )


def blank(value):
    if isinstance(value, str):
        return ""
    if isinstance(value, list):
        return [blank(v) for v in value]
    if isinstance(value, dict):
        return {k: blank(v) for k, v in value.items()}
    return value


class CustomStudio:
    def __init__(self, demo):
        self.demo = demo

    def update(self, item, **values):
        with self.demo.lock:
            item.update(values)
            self.demo.save()

    def request(self, payload):
        require(isinstance(payload, dict), "Add a custom video brief.")
        demo = self.demo
        action = payload.get("action", "prepare")
        if action == "save-template":
            return self.save_template(payload)
        if action == "render":
            with demo.lock:
                item = demo.state["content_items"].get(payload.get("id"))
                require(
                    item
                    and item.get("engine") == "custom-v1"
                    and (
                        item["progress"] == "awaiting_approval"
                        or item["progress"] == "failed"
                        and item.get("approved_at")
                    ),
                    "Prepare a custom prompt first.",
                )
                approved = plain(payload.get("enhanced_prompt", ""), 30000)
                require(approved, "Review and approve the enhanced prompt.")
                item.pop("render_progress",None)
                item.update(
                    enhanced_prompt=approved,
                    approved_at=timestamp(),
                    progress="writing",
                    status="draft",
                    stage="Composing",
                    error=None,
                )
                demo.save()
                demo.pool.submit(self.compose, item)
                return copy.deepcopy(item)
        parent = (
            demo.state["content_items"].get(payload.get("id"))
            if payload.get("id")
            else None
        )
        if parent:
            require(
                parent.get("engine") == "custom-v1"
                and parent["progress"] in ("ready", "failed", "awaiting_approval"),
                "Wait for the current custom video to finish.",
            )
            source = {**parent, **payload}
            source["context"] = payload.get("context", parent["context"])
            source["prompt"] = payload.get(
                "prompt", parent.get("enhanced_prompt", parent["prompt"])
            )
        else:
            source = payload
        workspace = source.get("workspace_id")
        profile = copy.deepcopy(
            parent["brand_snapshot"] if parent else demo.brand_context(workspace)
        )
        prompt = plain(source.get("prompt", ""), 12000)
        require(prompt, "Describe the video you want to make.")
        context = source.get("context", {})
        require(
            isinstance(context, dict)
            and set(context)
            <= set(("brand", "who", "facts", "tone", "do", "dont", "cta")),
            "Use the video context fields.",
        )
        for key, value in context.items():
            if isinstance(value, list):
                require(
                    len(value) <= 100
                    and all(isinstance(v, str) and len(v) <= 2000 for v in value),
                    "Use short context facts.",
                )
            else:
                plain(value, 12000)
        chips = source.get("chips", {})
        require(
            isinstance(chips, dict) and set(chips) <= set(("size", "length", "lang")),
            "Use size, length and language settings.",
        )
        chips = {
            "size": "9:16",
            "length": "20s",
            "lang": profile.get("languages", ["en"])[0],
            **chips,
        }
        require(
            chips["size"] in ("9:16", "1:1", "4:5", "16:9")
            and chips["length"] in ("15s", "20s", "30s", "60s")
            and chips["lang"] in ("en", "ms", "zh", "bilingual"),
            "Choose a supported size, length and language.",
        )
        media = source.get("media", [])
        require(
            isinstance(media, list) and len(media) <= 50, "Use up to 50 source files."
        )
        assets = {a["key"]: a for a in demo.state["assets"]}
        for entry in media:
            require(
                isinstance(entry, dict)
                and entry.get("key") in assets
                and entry.get("role") in ROLES,
                "Choose uploaded media and a valid media role.",
            )
            plain(entry.get("name", assets[entry["key"]].get("name", "Source")), 180)
        require(
            not media or source.get("permission") is True,
            "Confirm permission to use these files and visible people.",
        )
        reuse = source.get("reuse_id")
        require(
            not reuse or reuse in demo.state["custom_templates"],
            "Choose a saved custom template.",
        )
        with demo.lock:
            require(
                sum(
                    i["progress"] in ACTIVE
                    for i in demo.state["content_items"].values()
                )
                < 8,
                "Let some videos finish first.",
            )
            item = {
                "id": uuid4().hex,
                "engine": "custom-v1",
                "template": "from-scratch",
                "workspace_id": workspace,
                "brand_snapshot": profile,
                "context": copy.deepcopy(context),
                "prompt": prompt,
                "chips": chips,
                "media": copy.deepcopy(media),
                "asset_keys": [m["key"] for m in media],
                "permission": source.get("permission", False),
                "reuse_id": reuse,
                "formats": [chips["size"]],
                "status": "draft",
                "progress": "queued",
                "stage": "Prepare",
                "created_at": timestamp(),
                "captions": {},
                "render_job_ids": {},
                "creative_plan": {"title": "From scratch"},
                "parent_id": parent["id"] if parent else None,
            }
            demo.state["content_items"][item["id"]] = item
            demo.save()
            demo.pool.submit(self.prepare, item)
            return copy.deepcopy(item)

    def root(self, item):
        root = self.demo.store.root / "local/custom-projects" / item["id"]
        root.mkdir(parents=True, exist_ok=True)
        return root

    def fail(self, item, error):
        import traceback

        (self.root(item) / "error.log").write_text(
            traceback.format_exc(), encoding="utf-8"
        )
        self.update(
            item,
            progress="failed",
            status="failed",
            stage="Needs attention",
            error=(
                str(error)
                if isinstance(error, (PlanError, ValueError))
                else "Custom generation failed. Check the local project diagnostics."
            ),
        )

    def prepare(self, item):
        demo = self.demo
        root = self.root(item)
        site = root / "composition"
        media_dir = site / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.update(item, progress="writing", stage="Preparing sources")
            demo.director.state.initialize()
            assets = {a["key"]: a for a in demo.state["assets"]}
            prepared = []
            facts = []
            reference = []
            context = item["context"]
            facts.append(
                {
                    "source": "Brand profile and video context",
                    "text": "\n".join(
                        str(v)
                        for key in ("brand", "who", "facts", "cta")
                        for v in (
                            context.get(key, [])
                            if isinstance(context.get(key), list)
                            else [context.get(key, "")]
                        )
                    ),
                }
            )
            vision = Selection.from_env("VISION").adapter()
            parent = demo.state["content_items"].get(item.get("parent_id"))
            reuse = bool(
                parent
                and parent.get("prepared")
                and parent["media"] == item["media"]
                and parent["context"] == item["context"]
            )
            if reuse:
                shutil.copytree(
                    self.root(parent) / "composition/media",
                    media_dir,
                    dirs_exist_ok=True,
                )
                prepared = copy.deepcopy(parent["prepared"])
                facts = copy.deepcopy(parent["facts"])
                reference = copy.deepcopy(parent.get("reference_style", []))
            else:
                for index, entry in enumerate(item["media"]):
                    asset = assets[entry["key"]]
                    path = demo.store.path(asset["key"])
                    role = entry["role"]
                    name = entry.get("name") or asset.get("name") or path.stem
                    filename = f"{index:02d}" + path.suffix.lower()
                    target = media_dir / filename
                    shutil.copy2(path, target)
                    row = {
                        "name": name,
                        "role": role,
                        "file": "media/" + filename,
                        "kind": asset["kind"],
                    }
                    if role != "reference":
                        facts.append({"source": name, "text": name})
                    if asset["kind"] == "image":
                        if role == "screen recording":
                            frames = screen_frames(
                                target, media_dir / f"screen-{index}", True
                            )
                            row["frames"] = "media/" + f"screen-{index}"
                            row["n"] = frames["n"]
                            row["file"] = row["frames"] + "/00001.jpg"
                            target.unlink()
                            safe = site / row["file"]
                        else:
                            safe = path
                        info = describe(
                            demo.director.state,
                            item["workspace_id"],
                            vision,
                            asset,
                            safe,
                        )
                        if role == "reference":
                            reference.append(info["description"])
                        else:
                            if role == "product":
                                import numpy as np, cv2

                                image = ImageOps.exif_transpose(
                                    Image.open(path)
                                ).convert("RGBA")
                                pixels = np.array(image)
                                white = (pixels[:, :, :3].min(2) > 240).astype("uint8")
                                _, labels = cv2.connectedComponents(white)
                                edge = (
                                    set(labels[0])
                                    | set(labels[-1])
                                    | set(labels[:, 0])
                                    | set(labels[:, -1])
                                )
                                edge.discard(0)
                                pixels[:, :, 3][np.isin(labels, list(edge))] = 0
                                image = Image.fromarray(pixels)
                                bbox = image.getbbox()
                                require(
                                    bbox,
                                    "Use a product image with a visible subject against its background.",
                                )
                                image = image.crop(bbox)
                                target = media_dir / f"{index:02d}.png"
                                image.save(target)
                                row["file"] = "media/" + target.name
                            try:
                                text = (
                                    ""
                                    if role == "screen recording"
                                    else "\n".join(r["text"] for r in ocr_image(path))
                                )
                            except (ValueError, RuntimeError):
                                text = ""
                            if text:
                                facts.append(
                                    {"source": name + " (OCR)", "text": text[:10000]}
                                )
                    elif asset["kind"] == "document":
                        facts.append(
                            {"source": name, "text": document_text(path)[:30000]}
                        )
                    elif asset["kind"] == "video":
                        thumb = media_dir / f"{index:02d}-poster.jpg"
                        command(["-i", target, "-frames:v", "1", thumb])
                        row["poster"] = "media/" + thumb.name
                        if role == "screen recording":
                            frames = screen_frames(
                                target, media_dir / f"screen-{index}", True
                            )
                            row["frames"] = "media/" + f"screen-{index}"
                            row["n"] = frames["n"]
                            row["file"] = row["frames"] + "/00001.jpg"
                            row["poster"] = row["file"]
                            target.unlink()
                            thumb.unlink()
                        if role == "reference":
                            reference.append(
                                describe(
                                    demo.director.state,
                                    item["workspace_id"],
                                    vision,
                                    asset,
                                    thumb,
                                )["description"]
                            )
                        if role == "talking head" and probe(path)["audio"]:
                            require(
                                probe(path)["duration"] <= 300,
                                "Use talking-head clips of up to five minutes in custom mode.",
                            )
                            speech, audio = remix(
                                path,
                                media_dir / f"talk-{index}",
                                item["chips"]["lang"],
                                item["chips"]["length"],
                                "natural",
                            )
                            row.update(
                                frames=f"media/talk-{index}/frames",
                                n=speech["n"],
                                words=speech["words"],
                                audio=f"media/talk-{index}/speech.mp4",
                                speech_duration=audio[0]["dur"],
                            )
                            row["poster"] = row["frames"] + "/00001.jpg"
                            facts.append(
                                {
                                    "source": name + " (transcript)",
                                    "text": " ".join(w["w"] for w in speech["words"]),
                                }
                            )
                    if role != "reference":
                        prepared.append(row)
                    else:
                        private = root / "reference"
                        private.mkdir(exist_ok=True)
                        shutil.move(str(target), str(private / target.name))
                        if asset["kind"] == "video" and thumb.exists():
                            shutil.move(str(thumb), str(private / thumb.name))
                logo_key = item["brand_snapshot"].get("logo_asset_key") or item[
                    "brand_snapshot"
                ].get("logo_key")
                logo_asset = assets.get(logo_key)
                if logo_asset:
                    logo = demo.store.path(
                        logo_asset.get("transparent_key") or logo_key
                    )
                    dest = media_dir / ("brand-logo" + logo.suffix)
                    shutil.copy2(logo, dest)
                    prepared.append(
                        {
                            "name": "Brand logo",
                            "role": "logo",
                            "file": "media/" + dest.name,
                            "kind": "image",
                        }
                    )
            visuals = [
                m
                for m in prepared
                if m["role"] not in ("logo", "music", "document")
                and m["kind"] in ("image", "video")
            ]
            require(
                len(visuals) <= 24, "Use at most 24 visual files for one custom video."
            )
            title = context.get("brand") or item["brand_snapshot"].get(
                "business_name", "Your video"
            )
            rows = [
                {"title": m["name"], "text": "", "img": m.get("poster") or m["file"]}
                for m in visuals
            ] or [{"title": title, "text": context.get("who", ""), "img": ""}]
            cta = context.get("cta") or item["brand_snapshot"].get("default_cta", "")
            if cta:
                rows.append(
                    {
                        "title": cta,
                        "text": item["brand_snapshot"]
                        .get("contact", {})
                        .get("website", ""),
                        "img": next(
                            (m["file"] for m in prepared if m["role"] == "logo"), ""
                        ),
                    }
                )
            lines = [
                f"Format: {item['chips']['size']}, {item['chips']['length']}, { {'en':'English','ms':'Malay','zh':'Chinese','bilingual':'Bilingual (two languages)'}[item['chips']['lang']]}.",
                f"Brand: {title}. Tone: {context.get('tone','')}",
                f"Audience and context: {context.get('who','')}",
                f"Allowed facts: {context.get('facts','')}",
                f"Include: {context.get('do','')}",
                f"Avoid: {context.get('dont','')}",
            ]
            if visuals:
                lines.append("Media order: " + ", ".join(m["name"] for m in visuals))
            lines.extend(
                f"On-screen text {i+1}: {row['title']} | {row['text']}"
                for i, row in enumerate(rows)
            )
            lines.append(
                "Use the saved brand colours and logo, real media and only the approved copy."
            )
            addition = "\n".join("[+] " + line for line in lines)
            default = {"enhanced_prompt": item["prompt"] + "\n\n" + addition}
            self.update(item,stage="Enhancing prompt")
            adapter = Selection.from_env("TEXT").adapter()

            def validate(value):
                require(
                    isinstance(value, dict)
                    and set(value) == {"enhanced_prompt"}
                    and isinstance(value["enhanced_prompt"], str)
                    and 0 < len(value["enhanced_prompt"]) <= 30000,
                    "Return an enhanced prompt with every addition marked [+].",
                )
                require(
                    item["prompt"] in value["enhanced_prompt"],
                    "Keep the original prompt verbatim alongside marked additions.",
                )

            enhanced = demo.director.state.generate(
                item["workspace_id"],
                adapter,
                "text",
                (HERE / "SKILL.md").read_text(encoding="utf-8")
                + "\nEnhance only. Preserve the original intent. Mark EVERY addition [+]. Do not add a concept or unsourced claims. Return enhanced_prompt only.",
                json.dumps(
                    {
                        "original_prompt": item["prompt"],
                        "context": context,
                        "facts": facts,
                        "media": prepared,
                        "reference_style": reference,
                        "chips": item["chips"],
                        "default_plan": default,
                    },
                    ensure_ascii=False,
                ),
                {"title": "custom_enhance", **schema(default)},
                validate,
            )
            (root / "enhanced_prompt.md").write_text(
                enhanced["enhanced_prompt"], encoding="utf-8"
            )
            self.update(
                item,
                progress="awaiting_approval",
                stage="Review enhanced prompt",
                enhanced_prompt=enhanced["enhanced_prompt"],
                facts=facts,
                prepared=prepared,
                default_scenes=rows,
                reference_style=reference,
                mock=adapter.provider == "mock",
            )
        except Exception as error:
            self.fail(item, error)

    def compose(self, item):
        demo = self.demo
        root = self.root(item)
        site = root / "composition"
        try:
            adapter = Selection.from_env("TEXT").adapter()
            allowed = {m.get("poster") or m["file"] for m in item["prepared"]} | {
                m["file"] for m in item["prepared"]
            }
            default = {
                "html": (HERE / "layout.html").read_text(encoding="utf-8"),
                "scenes": item["default_scenes"],
                "pace": "chill",
                "music": "lofi",
            }
            if item.get("reuse_id"):
                default["html"] = demo.store.path(
                    demo.state["custom_templates"][item["reuse_id"]]["html_key"]
                ).read_text(encoding="utf-8")
            edited = []
            for match in re.finditer(
                r"^[ \t]*(?:\[\+\][ \t]*)?On-screen text (\d+):[ \t]*(.*?)[ \t]*\|[ \t]*(.*?)[ \t]*$",
                item["enhanced_prompt"],
                re.M,
            ):
                index = int(match[1]) - 1
                require(
                    0 <= index < len(item["default_scenes"]),
                    "Keep valid on-screen text numbers.",
                )
                edited.append(
                    {
                        "title": match[2],
                        "text": match[3],
                        "img": item["default_scenes"][index]["img"],
                    }
                )
            if edited:
                default["scenes"] = edited
            elif (
                "Exact screen copy:" not in item["enhanced_prompt"]
                and adapter.provider == "mock"
            ):
                raise PlanError(
                    "Add an on-screen text line before generating this Mock preview, or use an AI model to interpret a freeform brief."
                )
            prompt = item["enhanced_prompt"]
            spec = (HERE / "SKILL.md").read_text(encoding="utf-8")
            last = []
            for attempt in range(3):
                self.update(
                    item,
                    stage=(
                        "Composing" if not attempt else f"Fixing layout ({attempt+1}/3)"
                    ),
                    progress="writing",
                )
                result = demo.director.state.generate(
                    item["workspace_id"],
                    adapter,
                    "text",
                    spec
                    + "\nCOMPOSE ONLY the approved prompt. Return html, scenes, pace and music. Read ALL copy/images from CFG.content.scenes (each has title,text,img). Build exactly one scene per content item in the listed order. CFG.media includes prepared frame sequences and speech timing; animate those real frames, never fabricate footage. The host fixes scene durations and speech audio when provided. Use relative ../../engine/base.js and base.css, no external resources or fetch. Do not add visible copy absent from the approved prompt. Use responsive W,H geometry and at least 22*STUDIO.U text. Style custom must declare its font families (PJS or Inter); do not rely on undefined font variables. Return JSON.",
                    json.dumps(
                        {
                            "approved_prompt": prompt,
                            "brand": item["brand_snapshot"],
                            "media": item["prepared"],
                            "previous_issues": last,
                            "default_plan": default,
                        },
                        ensure_ascii=False,
                    ),
                    {"title": "custom_compose", **schema(default)},
                    lambda value: validate_composition(
                        value,
                        prompt,
                        allowed,
                        " ".join(f["text"] for f in item["facts"])
                        + " "
                        + item["prompt"],
                    ),
                )
                if item.get("reuse_id"):
                    result["html"] = default["html"]
                cfg = {
                    **item["chips"],
                    "template": "from-scratch",
                    "mode": "from-scratch",
                    "pace": result["pace"],
                    "style": "custom",
                    "music": result["music"],
                    "brand": brand_object(item["brand_snapshot"]),
                    "content": {"scenes": result["scenes"]},
                    "approved_text": prompt,
                }
                cfg["brand"]["logo"] = next(
                    (m["file"] for m in item["prepared"] if m["role"] == "logo"), ""
                )
                cfg["media"] = item["prepared"]
                if not re.search(
                    r"\b(?:silent|mute|no speech|no audio|music only)\b",
                    item["enhanced_prompt"],
                    re.I,
                ):
                    clips = {
                        m.get("poster") or m["file"]: m
                        for m in item["prepared"]
                        if m.get("audio")
                    }
                    if clips:
                        import math

                        beat = 60 / (
                            {"chill": 90, "upbeat": 112, "hype": 128}[cfg["pace"]]
                        )
                        cursor = 0
                        durations = []
                        audio = []
                        remaining = max(
                            2,
                            (int(item["chips"]["length"][:-1]) - 2.5)
                            / len(result["scenes"]),
                        )
                        for row in result["scenes"]:
                            clip = clips.get(row["img"])
                            duration = max(
                                remaining, clip["speech_duration"] if clip else 0
                            )
                            duration = math.ceil(duration / beat) * beat
                            durations.append(duration)
                            if clip:
                                audio.append(
                                    {
                                        "file": str((site / clip["audio"]).resolve()),
                                        "t0": cursor,
                                        "dur": clip["speech_duration"],
                                        "gain": 1,
                                    }
                                )
                            cursor += duration
                        require(
                            cursor <= 120,
                            "Reduce the number or length of speech clips for this video.",
                        )
                        cfg["sceneDurations"] = durations
                        cfg["audio"] = audio
                music = next(
                    (m["file"] for m in item["prepared"] if m["role"] == "music"), None
                )
                if music:
                    cfg["music_file"] = str((site / music).resolve())
                (site / "template.html").write_text(result["html"], encoding="utf-8")
                (site / "render.json").write_text(
                    json.dumps(cfg, ensure_ascii=False), encoding="utf-8"
                )
                self.update(item, stage="Checking layout", progress="writing")
                self.worker(item, site, root / "video.mp4", check=True)
                qa = json.loads((root / "qa.json").read_text(encoding="utf-8"))
                last = qa["issues"]
                if not last:
                    visual = Selection.from_env("VISION").adapter()
                    answer = {"issues": []}
                    answer = demo.director.state.generate(
                        item["workspace_id"],
                        visual,
                        "vision",
                        "Inspect the contact sheet for unreadable contrast, covered faces, blank frames or content contrary to the approved prompt. Return issues only; no invented claims.",
                        json.dumps(
                            {"approved_prompt": prompt, "default_plan": answer},
                            ensure_ascii=False,
                        ),
                        {"title": "custom_visual_qa", **schema(answer)},
                        lambda v: require(
                            isinstance(v, dict) and isinstance(v.get("issues"), list),
                            "Return visual issues.",
                        ),
                        (
                            None
                            if visual.provider == "mock"
                            else [image_payload(root / "qa.jpg")]
                        ),
                    )
                    last = answer["issues"]
                    item["vision_mock"] = visual.provider == "mock"
                if not last:
                    break
                default = result
            require(
                not last,
                "Layout checks did not pass: "
                + json.dumps(last, ensure_ascii=False)[:1800],
            )
            self.update(
                item,
                stage="Rendering",
                progress="rendering",
                config=cfg,
                creative_plan={
                    "title": result["scenes"][0]["title"] or "From scratch",
                    "scenes": [],
                },
            )
            job = {
                "id": uuid4().hex,
                "name": "From scratch",
                "content_id": item["id"],
                "status": "rendering",
                "version": 1,
                "timeline": {"ratio": item["chips"]["size"]},
            }
            with demo.lock:
                demo.state["jobs"].append(job)
                item["render_job_ids"] = {item["chips"]["size"]: job["id"]}
                demo.save()
            self.worker(item, site, root / "video.mp4")
            info = probe(root / "video.mp4")
            video_key = f'local/outputs/{job["id"]}.mp4'
            poster_key = f'local/outputs/{job["id"]}.jpg'
            demo.store.upload(video_key, root / "video.mp4", "video/mp4")
            command(
                [
                    "-i",
                    root / "video.mp4",
                    "-frames:v",
                    "1",
                    demo.store.path(poster_key),
                ]
            )
            self.update(item,stage="Writing captions",progress="writing")
            captions = make_captions(
                item["brand_snapshot"],
                {"template": "custom", "content": cfg["content"]},
                item["facts"],
            )
            with demo.lock:
                job.update(
                    status="ready_for_review",
                    result={
                        "video_key": video_key,
                        "thumbnail_key": poster_key,
                        "duration": info["duration"],
                    },
                )
                item.update(
                    progress="ready", stage="Ready for review", captions=captions
                )
                demo.save()
        except Exception as error:
            self.fail(item, error)
            with demo.lock:
                for job in demo.state["jobs"]:
                    if (
                        job.get("content_id") == item["id"]
                        and job["status"] == "rendering"
                    ):
                        job["status"] = "failed"
                demo.save()

    def worker(self, item, site, target, check=False):
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONPATH"] = os.pathsep.join(
            [
                str(Path(__file__).resolve().parents[1]),
                *[
                    str(Path(v).resolve())
                    for v in env.get("PYTHONPATH", "").split(os.pathsep)
                    if v
                ],
            ]
        )
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "editor.custom_render",
                str(site.resolve()),
                str(target.resolve()),
                *(["--check"] if check else []),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        from threading import Timer

        def stop_worker():
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        capture_output=True,
                    )
                else:
                    process.kill()

        deadline = Timer(1200, stop_worker)
        deadline.daemon = True
        deadline.start()
        with (self.root(item) / ("check.log" if check else "render.log")).open(
            "w", encoding="utf-8"
        ) as log:
            for line in process.stdout:
                log.write(line)
                log.flush()
                match = re.match(r"PROGRESS (\d+) (\d+)", line)
                if match:
                    self.update(
                        item,
                        render_progress={"done": int(match[1]), "total": int(match[2])},
                    )
        code = process.wait(timeout=1200)
        deadline.cancel()
        require(
            code == 0 or check and (self.root(item) / "qa.json").is_file(),
            "Custom renderer failed. Review the local project diagnostics.",
        )

    def save_template(self, payload):
        demo = self.demo
        item = demo.state["content_items"].get(payload.get("id"))
        require(
            item and item.get("engine") == "custom-v1" and item["progress"] == "ready",
            "Render a custom video before saving its layout.",
        )
        name = plain(payload.get("name", ""), 80)
        require(name, "Name this custom template.")
        key = uuid4().hex
        html_key = f"local/custom-templates/{key}/template.html"
        path = demo.store.path(html_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.root(item) / "composition/template.html", path)
        job = next(
            j for j in demo.state["jobs"] if j["id"] in item["render_job_ids"].values()
        )
        preview = "local/template-previews/custom-" + key + ".mp4"
        thumbnail = "local/template-previews/custom-" + key + ".jpg"
        demo.store.upload(
            preview, demo.store.path(job["result"]["video_key"]), "video/mp4"
        )
        demo.store.upload(
            thumbnail, demo.store.path(job["result"]["thumbnail_key"]), "image/jpeg"
        )
        demo.state.setdefault("template_previews", {})["custom-" + key] = {
            "video_key": preview,
            "thumbnail_key": thumbnail,
        }
        row = {
            "id": key,
            "name": name,
            "html_key": html_key,
            "schema": blank(item["config"]["content"]),
            "workspace_id": item["workspace_id"],
            "preview": preview,
            "thumbnail": thumbnail,
        }
        with demo.lock:
            demo.state["custom_templates"][key] = row
            demo.save()
        return copy.deepcopy(row)

    def install_preview(self, source):
        source = Path(source)
        movie = source / "sample/sample.mp4"
        require(movie.is_file(), "Custom sample video is missing.")
        video = "local/template-previews/from-scratch.mp4"
        poster = "local/template-previews/from-scratch.jpg"
        self.demo.store.upload(video, movie, "video/mp4")
        command(
            ["-ss", "1", "-i", movie, "-frames:v", "1", self.demo.store.path(poster)]
        )
        self.demo.state.setdefault("template_previews", {})["from-scratch"] = {
            "video_key": video,
            "thumbnail_key": poster,
        }
        self.demo.save()
