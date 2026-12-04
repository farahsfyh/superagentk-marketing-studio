---
name: showcase-reel
description: Turn 3-12 photos plus the Brand profile into a 16:9 "Showcase tour" video, a carousel that glides through products, services or a process one photo at a time, with one short line per photo, numbered steps and music. Use for "showcase tour", "tour our services", "step-by-step process video", "product walkthrough from photos".
---

# Showcase tour (16:9 carousel)

The only field is the **Brand profile**, plus 3 to 12 photos. You write one short on-screen line per photo from the profile and from what each photo actually shows. The script turns them into a carousel tour:

- The photos sit as cards on the right. The current one is large, the next waits on the right, and the previous slides away.
- The carousel glides one step per photo. **Every photo is shown once.** The current card makes one slow pan through its photo; there's no zoom pulsing on the beat and no repeated crops of the same image.
- Copy sits in a column on the left: step number, the line, and a progress bar.
- Photo 1 is the title and the last photo is the call to action.

Script: `scripts/showcase_reel.py`. Fonts: `fonts/`. Worked example: `examples/car-detailing-tour.json` (10 photos of a detailing studio, 5 s each = 50 s).

## What you write

For each photo, in tour order, one `text` line:

| Position | Role | Example |
|---|---|---|
| Photo 1 | title: what the tour is | `Inside a full *car detail*` |
| Photos 2 … n-1 | numbered steps (`01 / 08` …): one action or feature, what the photo shows | `Clean between every spoke` |
| Last photo | call to action, from the profile's Default call to action if set | `Book your *detailing session*` |

Rules:

- 3–8 words, verb-first for steps, one idea per photo. `*word*` highlights in the accent colour (title and CTA only, usually).
- **Facts come only from the Brand profile and the photos.** No invented prices, durations, guarantees, product brands, awards or results.
- Write in the profile's Default language. Keep product and service names as the profile spells them.

## Brand profile → video

| Brand profile field | Used for |
|---|---|
| Business name | small kicker above the title and the CTA |
| Products or services, One-line description, Business claims | the facts you're allowed to write from |
| Default language / Tone | language of every line / wording style (Playful → lighter verbs, Premium → fewer words) |
| Default call to action | the CTA button on the last photo (no button if blank) |
| Contact: website, WhatsApp, phone | contact line under the CTA (blank fields skipped) |
| Font | `Clean sans`, `Display bold`, `Modern sans`, `Friendly sans`, `Editorial serif`, `Classic serif`, `Chinese sans` (`FONT_MAP`) |
| Background / Text / Accent colour | ground, copy and accent. The default is a dark studio look (charcoal, copper) |

If the CTA or contact fields are blank, the last scene still works. Tell the user in one line that filling them in will add a button and contact line.

## Pacing

- `seconds_per_photo`: 4–7, default 5 (8 beats at 96 BPM). 10 photos = 50 s. Use 4 for long lists (10–12 photos), and 6–7 only for 3–5 photos.
- The glide between photos takes 0.75 s. The copy enters as the card lands and leaves during the next glide, and the progress bar fills while each step is on screen.
- `focus` [x, y] keeps the subject in the card horizontally. `pan` [start, end] (0–1 of the free height) sets the vertical pan direction. The default alternates top→bottom and bottom→top. Aim the pan so it ends on the action (hands, tool, product).
- Music: warm house groove at 96 BPM, a soft whoosh on every glide, a short drum breakdown at about 60%, and it resolves on the last photo. It's generated, so it's royalty-free, and mastered to about -14 LUFS.

## Workflow

1. Read the Brand profile and look at every photo. Order them as the real sequence (arrival → steps → result) or from hero to detail.
2. Write `job.json` from the example: `brand_profile` (object, or a path to a JSON file using the field names in the testimonial skill's example), `photos` [{file, focus, pan?, text}], `seconds_per_photo`.
3. `python3 scripts/showcase_reel.py stills job.json` and look at the sheet (one frame per photo): crops, text wrapping, the CTA.
4. `python3 scripts/showcase_reel.py render job.json`. Output: 1920x1080, 30 fps, H.264 + AAC. 50 s takes about 4–5 minutes.
5. Check a few frames mid-glide. If a folder on the user's computer is connected, save the video next to the photos. Tell the user in one line what it shows and what's missing from the profile.

## Requirements

Python 3 with numpy, scipy, Pillow and soundfile, plus ffmpeg and the Inter fonts at `/usr/share/fonts/opentype/inter/`.


## SuperAgentK integration

Every starter Showcase tour generation and revision is rendered through `editor/showcase_reel.py`. The Director supplies approved, fact-grounded copy and the selected photo order. Mock uses neutral captions when it cannot describe a photo; review each line/photo before approval. No reference car-detailing claims, subject coordinates or contact details are client defaults.

The app uses 5 seconds per photo, or 4 for 10–12 photos (12–48 seconds total). A shorter revision uses 4 seconds per photo; language revisions retain pacing. Each main photo appears once, with neighbouring cards visible during the glide. First photo is the title and last is the closing scene. Optional CTA button/contact come only from Brand profile, with literal codes preserved. Missing CTA/contact are omitted; the form explains how to add them.

Client photos are fully contained inside cards, without the example's subject-specific crops/pans. Text stays to the left. Native 16:9 is fitted as a complete composition into other ratios. Custom colours, uploaded fonts, CJK fonts and real renderer-overlaid logos use the existing pipeline. Bundled Inter/Cormorant fonts avoid Linux-only font paths. Additive version-1 `showcase_reel` timeline configuration; no stored-state migration or new dependency.

`examples/job.json` is a portable placeholder. The supplied worked example and sample video remain private; install approved preview files with `--template-previews` as described in `editor/LOCAL_DEMO.md`.
