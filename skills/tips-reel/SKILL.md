---
name: tips-reel
description: Turn a topic plus the Brand profile (and 1-4 photos) into a 25s 16:9 "Three tips" video with a hook, three tips and a sign-off, made to feel hand-made rather than robotic (dealt photo cards, handwritten notes, scribbled underlines, beat-synced music). Use for "three tips video", "quick tips", "how-to tips on a topic".
---

# Three tips (16:9)

The inputs are the **Brand profile** and a **Topic for your three tips**, plus 1–4 photos. You write the hook, three tips and a sign-off from the topic and the profile. The script renders a 25 s video that feels hand-made, not like a slideshow:

- Photos are **dealt onto the table** like prints. Each tip's card lands on top of the last one, which sinks and darkens.
- Headlines **pop in word by word** with a small overshoot. The key phrase gets a **hand-scribbled underline**.
- A **handwritten note** (Caveat) writes itself on, then a hand-drawn arrow points at the photo.
- A big outlined tip number and progress dots show where you are.
- The **sign-off words slam in on three beats** with a small camera shake.
- Music: a 120 BPM funky groove (muted-guitar chops, bass, drums). Card deals get a whoosh and a thud, handwriting gets a pen-scratch sound, and the sign-off gets three hits.

Script: `scripts/tips_reel.py`. Fonts: `fonts/` (Caveat, Poppins, Cormorant; all OFL). Portable job: `examples/job.json`. The supplied "Keep fried chicken crispy" worked example stays in the private sample folder.

## Writing the copy

| Field | Rules | Example |
|---|---|---|
| `hook.question` | handwritten, 3–6 words, speaks to the viewer | `Love that first crunch?` |
| `hook.kicker` | 2–4 words | `Three quick tips` |
| `hook.title` | the topic as a promise, 3–6 words, one `*key word*` | `Keep fried chicken *crispy*` |
| `tips[].headline` | an action, verb first, 3–6 words, one `*key phrase*` | `Rest it on a *wire rack*` |
| `tips[].note` | handwritten "why", 3–6 words | `Let air circulate underneath.` |
| `outro.words` | 2–4 short beats ending on the payoff (the last word is in the accent colour) | `Dip. Bite. Crunch.` |

- **Specific beats broad.** If the topic is broad ("AI"), narrow it before writing ("Writing better prompts for meeting notes"), using the Brand profile's products and services.
- **Facts only from the topic, the Brand profile and general practical knowledge** that you're sure of. No statistics, prices, claims, brand names or results the user didn't give. Tips must be things a viewer can actually do.
- Write in the Brand profile's Default language; Tone sets the voice (Playful → more puns in notes, Professional → plainer).
- What makes it not robotic: one emotional hook question, active verbs, and notes written as a person would scribble them. Don't use "Tip: …" sentences or filler adjectives.

## Brand profile → video

| Field | Used for |
|---|---|
| Default language, Tone | language and voice of all copy |
| Products or services, One-line description, Target audience | choosing and narrowing the topic, and examples inside the tips |
| Default call to action | line under the sign-off (skipped if blank) |
| Contact: website, WhatsApp, phone | contact line under the CTA (blank fields skipped) |
| Logo | small logo on a white plate at the end |
| Font | headline font (`Clean sans`, `Display bold`, `Modern sans`, `Friendly sans`, `Editorial serif`, `Classic serif`, `Chinese sans`). The handwriting stays Caveat |
| Background / Text / Accent colour | table colour, copy, and accent (numbers, notes, arrows, emphasis). The underline uses `theme.accent_2` |

## Photos

- 1–4 photos are mapped to hook, tip 1, tip 2 and tip 3. With fewer photos, they repeat with a tighter crop: 1 → [1,1,1,1], 2 → [1,2,1,2], 3 → [1,2,3,1].
- Cards are square (800 px), so set `focus` [x, y] on the subject. Each photo should show the tip's action (the rack, the box, the dip) so the arrow points at something meaningful. If a photo doesn't show the tip, set `"arrow": false` on that tip.
- If the only photos have old text baked in, crop it away first. Never cover it with a patch.

## Workflow

1. Read the Brand profile and the topic, and narrow the topic if it's broad. Look at the photos and decide the order.
2. Write `job.json` from the example: `topic`, `brand_profile` (object or a JSON path), `photos`, `hook`, `tips` (exactly 3), `outro`.
3. `python3 scripts/tips_reel.py stills job.json` and look at the sheet: headline wrapping (at most 3 lines), whether the note arrow reaches the card, the outro.
4. `python3 scripts/tips_reel.py render job.json`. Output: 1920x1080, 30 fps, 25 s, H.264 + AAC, about -14 LUFS, in about 2–3 minutes.
5. If a folder on the user's computer is connected, save the video next to the photos. Tell the user in one line what the tips are and what's missing from the profile (CTA, contact).

## Timeline (fixed, 120 BPM)

| Time | Scene |
|---|---|
| 0.0 | hook card dealt; question handwritten; kicker + title pop; key word underlined |
| 4.0 / 10.0 / 16.0 | tip card dealt over the last; number + `TIP n`; headline pops; underline; note + arrow at about +1.3 s |
| 22.0 | sign-off words slam on beats (with shake), then CTA, contact and logo |

## Requirements

Python 3 with numpy, scipy, Pillow and soundfile, plus ffmpeg and the Inter fonts at `/usr/share/fonts/opentype/inter/`.


## SuperAgentK integration

Every starter `tips-explainer` generation and revision uses `editor/tips_reel.py`. The edit remains 25 seconds (750 frames): hook 0, tips 4/10/16, sign-off 22, original 120 BPM score with card and handwriting effects. Native 16:9 is default; other ratios contain the entire landscape composition. Client photos fit fully inside cards, without sample crop coordinates or repeated-photo zooms. Selected order is retained. Arrows are omitted because a subject-to-tip correspondence is not automatically verified.

The form accepts a specific topic (72 characters/12 words, at most 24 Chinese characters) and three optional exact tip headlines (60 characters/6 words, at most 20 Chinese characters). The server-only copy adapter uses the existing text provider and usage ledger. It writes a hook, exactly three short actions/why-notes and a 2–4-beat sign-off from the topic, actual brand data and general practical knowledge. Supplied headlines are preserved literally, including asterisks; emphasis is stored separately. Numeric/contact inventions fail validation; all advice still needs human review.

Mock works offline with generic goal/practice/review copy, or the supplied exact headlines, and generic notes. This limitation is stated in the UI; Mock is not a domain expert. Missing/invalid provider responses fall back to that copy, while strict campaign caps remain enforced. A configured provider drafts topic-specific copy. The same generated copy is reused across ratios, captions and caption rewrites; no second tips call per ratio. Shorter requests are rejected for this fixed edit, and older plans adopt 750 frames when regenerated.

Profile language controls copy; Malay/English/Chinese are supported, with a Chinese font replacing Caveat for Chinese text. Original Latin handwriting and portable bundled fonts are retained elsewhere. Actual transparent logos, CTA and website/WhatsApp/phone appear at sign-off only when supplied. Missing fields stay absent; no chicken sample copy or business facts become defaults.

Additive version-1 `tips_reel` timeline configuration. No package, key or state migration; a configured text provider is optional and uses existing server settings. Only this starter recipe permits four fields (topic plus three optional tips). `examples/job.json` is portable placeholder copy. Reference assets/config/video stay private and are installed through `--template-previews`.
