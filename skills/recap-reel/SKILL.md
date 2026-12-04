---
name: recap-reel
description: Edit 2-10 event photos/videos plus four context fields (brand profile, what was the event, what happened, who did it help) into a 16:9 mix-and-match recap video with music. Use for "event recap video", "mix and match video", "highlight reel from photos", "recap of the training/launch/workshop".
---

# Recap reel (16:9 mix and match)

The user uploads 2 to 10 photos and/or videos and fills in four fields. You return an edited 16:9 recap: a title card, a testimonial, split-screen montages, things that happened popping in as pills, a counting stat, and a branded end card. Everything is cut on a 120 BPM music bed. Act like a professional editor: every cut lands on the beat and each scene carries one idea.

Script: `scripts/recap_reel.py`. Portable configuration: `examples/job.json` (supply your own media). The human-reviewed AITraining2U worked example and media are stored privately, outside Git.

## Inputs

| Field | Becomes |
|---|---|
| **Brand profile** (name, logo, website, colours, one-line offer) | `brand` (logo, url), `theme` colours, end-card sub line and CTA |
| **What was the event?** (name, date, format) | title kicker (date) + title headline, end-card kicker |
| **What happened?** | caption pills (one short line per montage), list items (named things people made or did), the quote (only if a real quote is written in this field) |
| **Who did it help?** | stat scene (only if a number is given), otherwise a caption or the end-card headline |
| **Media** (2–10 photos/videos, any orientation) | panels, splits and full frames |

## Copy rules (strict)

- **Use only facts from the four fields.** Never invent numbers, quotes, names, job titles, results or venues. If a scene type needs a fact that isn't there (a stat without a number, a quote without a quote), drop that scene.
- Captions: 3–7 words, concrete ("Every concept, a hands-on lab."). Name artefacts over feelings ("Meeting Scribe, Daily Briefing" beats "amazing learning").
- Headlines: at most 3 short lines. Mark one emphasis phrase with `*...*`, which renders in the brand gradient.
- **Quote pairing:** put a quote on a wide or crowd shot, or on a photo of the person who said it. Never put it on a close-up of someone who didn't say it. Attribution follows what the user gave ("Participant" if no name).
- Use the brand profile's own wording for the offer and accreditation (e.g. "HRDC-claimable").

## Media handling

- Look at every file before planning, and set these fields:
  - `focus` [x, y] in source px: the faces or the action, so cover crops keep them.
  - `role`: `"hero"` (title card), `"quote"` (quote scene), `"group"` (stat or closing shot).
  - `trim` [in, out] seconds, for videos: the best 2–4 s.
- Portrait media go into split screens (duo/trio) or rounded panels next to text. Landscape media can go full frame. A portrait clip used as `full` gets a blurred copy of itself as background; never stretch it.
- Videos play muted under the music. If a clip is shorter than its scene, it is slowed down by up to 1.6x and then holds its last frame, so give clips of at least 2.5 s.
- **Never crop, cover or blur a face to fit text.** Text lives on the brand card, not on faces; pills sit in the lower third.
- If a source has burned-in captions or graphics, crop them out before using the file (ffmpeg `crop`). Don't paint over them.

## Scenes

Write `scenes` yourself (preferred), or leave it out and give `copy` for the auto-planner (see the example below).

| type | layout | needs | beats (0.5 s) |
|---|---|---|---|
| `title` | brand card: kicker + headline + sub + logo, media panel right | 1 media | 6 |
| `quote` | media panel left, gradient “ + quote + attribution right | 1 media, `quote`, `by` | 6 |
| `statement` | headline left, media panel right | 1 media | 5 |
| `duo` / `trio` | 2 or 3 media full height side by side, frosted caption pill | 2 or 3 media, `caption` | 5 |
| `full` | one media full frame (blurred fill if portrait), caption pill | 1 media, `caption` | 5 |
| `list` | headline + up to 5 items popping on the beat (2x2 grid when 4+, no panel) | `items` (`media` optional) | 7 |
| `stat` | number counts up, line below, media panel right | `number` ("1,500+"), `line`, 1 media | 7 |
| `end` | centred kicker, headline, sub, logo, url, optional CTA button | — | 7 |

Override a scene's length with `"beats"`. A good shape is title → quote/statement → 1–3 montages (duo/trio/full) → list → stat → end, which runs 15–30 s. Use each media item once where you can. If you must reuse one, change the layout or crop.

Auto-planner (`"copy"` in place of `"scenes"`): `kicker, title, sub, quote, quote_by, captions[], list{kicker, headline, items}, stat{number, line}, end{kicker, headline, sub, cta}`. It pairs portrait media into duos/trios, puts landscape media full frame, alternates layouts and ends with list → stat → end.

## Theme

`theme` = `bg` [2 colours, light], `glows` [3 soft accent colours], `ink`, `hero` [2–3 gradient colours for emphasis], `sub`, `pill` (dark tint for the glass captions), `accent`. Take them from the brand profile. Keep the card light, `ink` dark and `hero` saturated. The example uses the blue Copilot course theme.

## Workflow

1. Read the four fields and look at all the media. List the facts you may use.
2. Write `job.json`: `brand`, `theme`, `media` (with focus, role and trim), and `scenes`. Keep the user's four fields under `context` for the record.
3. `python3 scripts/recap_reel.py plan job.json` to check order and timing.
4. `python3 scripts/recap_reel.py stills job.json` and **look at the sheet**. Check that faces are in frame, text doesn't overlap, pills fit, and the logo is crisp.
5. `python3 scripts/recap_reel.py render job.json`. The output is 1920x1080, 30 fps, H.264, AAC, about -14 LUFS. It takes about 2–3 minutes per 20 s.
6. Pull frames at each scene start + 1.5 s, and on the stat's final value. If a folder on the user's computer is connected, save the video next to the media. Tell the user in one line what the recap shows.

## Requirements

Python 3 with numpy, scipy, Pillow and soundfile, plus ffmpeg/ffprobe and the Inter fonts at `/usr/share/fonts/opentype/inter/`. The logo should be a transparent PNG wordmark. If the user only has a JPG on white, key out the white first.

## SuperAgentK integration

Every new starter event-recap generation/revision attaches a version-1 recap_reel payload via editor.recap_reel. The local uploader supports 2–10 photos/clips, keeps their selected order and defaults to native 16:9. Other ratios fit the complete landscape composition; do not claim a native portrait redesign. The adapter keeps the existing 30-second template duration by distributing complete 0.5-second beats. Human-reviewed example scenes keep their original 19-second structure.

For arbitrary client footage, enable safe_media and safe_fit: contain whole images/clips within panels and keep montage pills in a separate band. Never guess faces or crop/blur people to fit captions. Use the real user fields only. Explicit participant quotes use a brand-only card to avoid an unverified person/quote pairing; an explicit count is required for statistics. Do not borrow any reference event, quote, count, contact or accreditation. Longer details stay in the social caption; only short complete phrases become highlight pills.

The server resolves registered asset keys, uses SDR video derivatives and thumbnails, and starts video readers afresh after contact-sheet review. Close readers after preflight/render. The supplied script has been adapted for configured FFmpeg/FFprobe, UTF-8, bundled OFL Inter or client/CJK fonts, safe media fitting and bounded text/logo sizing. The renderer uses the registered transparent brand logo and existing export, audio normalisation, review and publishing services. Install editor/requirements.txt. No new paid service is required.
