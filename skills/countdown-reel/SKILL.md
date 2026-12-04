---
name: countdown-reel
description: Turn 1-4 photos and a date into a 15s "countdown to a date" video with music (openings, launches, events, sales) in 9:16, 4:5, 1:1 or 16:9. Use for "countdown video", "opening soon video", "build anticipation for a date".
---

# Countdown reel

You get 1 to 4 photos, a date and a short context, for example "Our Subang Jaya studio opens on 19 December. Book a beginner class." You return a 15-second edited video that builds anticipation for the date. The numbers roll up and land on the day, and a call to action follows. Act like a professional editor, not a slideshow maker.

Script: `scripts/countdown_reel.py`. Fonts: `fonts/` (Cormorant Garamond, OFL). Portable configuration: `examples/job.json` (supply your own photos). The Pilates worked example and video are held in private local storage, outside Git.

## Formats

The user may choose one or several of these. If they don't say, ask once. In unattended runs, use 9:16.

| Format | Size | Layout |
|---|---|---|
| 9:16 Vertical | 1080x1920 | full-bleed photos, titles in the top band, counter inside an arch outline |
| 4:5 Portrait | 1080x1350 | same as vertical, tighter |
| 1:1 Square | 1080x1080 | same as vertical, tighter |
| 16:9 Landscape | 1920x1080 | photos inside an arch window on the right, text on the left |

`--format all` renders all four. **Template demo / sample videos are shown in 16:9 Landscape.**

## The edit (fixed, 100 BPM, every change on the beat)

| Time | Scene | Copy | Sound |
|---|---|---|---|
| 0.0 | Photo slot 1, slow push-in | title 1: the hook (question) + place as kicker | soft piano |
| 3.0 | Arch-shaped reveal -> slot 2 | title 2: the news | airy whoosh |
| 5.4 | Counter: background blurs (rack focus); numbers roll 1 -> day and slow to a stop | label ("Opening"), then month + place | tick per number, riser |
| 8.4 | Lands on the day with a small bump | | soft hit + bells, light groove starts |
| 9.6 | Arch reveal -> slot 3 | title 3: the offer + one body line | whoosh |
| 12.6 | Photo shrinks into an arch on the background colour: end card | "<line> <day month>" + CTA button | chime, resolve |

Photo slots by image count: 1 -> [1,1,1,1], 2 -> [1,1,2,2], 3 -> [1,2,3,3], 4 -> [1,2,3,4] (slot 4 = end card).

**Order the photos:** 1 = a calm wide/empty shot (the hook), 2 = an establishing/inviting shot, 3 = people or the experience (the offer), 4 = the best hero shot (end card). If there are people, put them in slot 3.

**Why it counts up and doesn't show "X days left":** the date never goes stale, whenever the post is seen. Don't add a "days left" number unless the user asks for it and gives the posting date.

## Copy rules

- **Use only facts from the user's context:** date, place, offer, CTA. Never invent a brand name, price, promo, address or booking link. If the user wants these on the end card, ask for them.
- Title 1: a question the audience would ask ("Curious about *reformer Pilates?*"). Title 2: the news, plainly ("Our Subang Jaya studio is *opening.*"). Title 3: the action + a body line from the context.
- Headlines: at most 2 lines and about 3 words per line. Mark one emphasis phrase per title with `*...*`, which renders as italic in the accent colour. Lines that are too long shrink automatically, but it's better to rewrite them shorter.
- Write the month in the user's language ("Disember" / "Januari" for Malay copy). `counter_label` is "Opening", "Launching", "Starts", "Dibuka" and so on.

## Workflow

1. **Look at every photo.** Choose the order (above). For each one, note:
   - `focus`: source px [x, y] to keep in frame (the subject's centre).
   - `subject_top`: source px y of the highest important thing (the top of the heads) on photos with people. Full-frame formats then frame the photo so the title block sits above it, so text never covers faces.
2. **Pick colours from the photos:**
   - `background` = a warm or neutral tone from the room (end card and 16:9 ground);
   - `ink` = a dark neutral;
   - `accent` = the strongest brand-ish tone in the photos (it must stay readable on the background);
   - `accent_light` = a lighter version of the accent;
   - `on_accent` = the CTA text colour (defaults to the background colour).
3. **Write `job.json`**, starting from `examples/job.json`. The fields are `images`, `focus`, `subject_top`, `date {day, month}`, `place`, `counter_label`, `colors`, `titles` (3: `headline`, optional `kicker`, `body`), `end {line, cta}` and `output`.
4. **Stills check.** Always view the sheet before rendering:
   ```bash
   python3 scripts/countdown_reel.py stills job.json --format 9:16
   ```
   Check for: text over faces or busy detail (fix with `subject_top`/`focus`), an awkward crop, and the end-card line fitting on one line.
5. **Render:**
   ```bash
   python3 scripts/countdown_reel.py render job.json --format 16:9   # or 9:16, 4:5, 1:1, all
   ```
   Output: `<output stem>_<format>_<WxH>.mp4`, 15.0 s, 30 fps, H.264 CRF 16, AAC 192k, about -14 LUFS. A render takes about 3 minutes per format.
6. **Verify:** pull frames at 3.3, 6.5, 8.6, 10.0, 11.5 and 14.5 s, check them, then deliver. If a folder on the user's computer is connected, save the videos next to the photos. Say in one line what the video shows, and that the brand name, logo and link can go on the end card if the user sends them.

## Craft notes (already handled by the script; keep them if you edit it)

- Transitions are arches, echoing arched rooms, mirrors and doorways. They reveal from the bottom centre with a thin outline in the background colour.
- Text sits on photos with a soft halo in the background colour and a top veil, which keeps it readable on busy interiors without a box.
- Numerals use lining figures (`lnum`). Cormorant's default old-style "1" reads as "I".
- Never draw text with zero alpha on the RGBA overlay. PIL overwrites the pixels, which erases text drawn earlier. The script skips invisible text.
- Requirements: Python 3, numpy, scipy, Pillow with raqm, soundfile, ffmpeg, Inter at `/usr/share/fonts/opentype/inter/` (otherwise it falls back to Cormorant).

## SuperAgentK integration

Every new starter Countdown generation/revision attaches a version-1 countdown_reel configuration through editor.countdown_reel. The app already asks for size ratios and defaults unattended requests to 9:16. Keep the user-selected photo order; never reuse the worked example's facts, offers, focus points or head positions.

For unreviewed client photos the server enables safe_fit: the entire photo fits in a separate picture area, and the portrait counter uses a solid background. This preserves faces without guessing coordinates. The reviewed Pilates sample can use the original full-bleed layout and supplied focus/subject_top positions. Keep the fixed 15-second, 100 BPM beat edit; reject shorter edits rather than silently changing the structure.

Copy uses a neutral hook question, the exact supplied occasion/date and the client's existing CTA (or a neutral save-the-date reminder). The month and year are localised and preserved; no days-left calculation is made. The adapter renders a preflight contact sheet and uses the existing logo, audio normalisation, export checks, approval policy and queue. During development inspect sheets and decoded verification frames before accepting renderer changes.

The script uses the configured FFmpeg executable, UTF-8 job files and bundled OFL Cormorant fonts. On systems without RAQM, fontTools maps the font's own lnum substitutions into an in-memory font; it keeps the intended numeral design without an external DLL. Client/CJK font overrides remain supported. Install editor/reel-requirements.txt.
