---
name: before-after-reel
description: Turn a before image and an after image (redesign, renovation, makeover, packaging, UI, room) into a 15.6s transformation video with music in 9:16, 4:5, 1:1 or 16:9. Use for "before-after video", "transformation video", "reveal video" from two photos.
---

# Before/after transformation reel

Two images of the same thing (same shot, before and after) in. Out: a 15.6-second edited reel with a light-sweep reveal, labelled callouts, a compare slider, a side-by-side, an end card and a beat-synced soundtrack. Works like a professional editor, not a slideshow.

Script: `scripts/before_after.py`. Portable configuration: `examples/job.json` (supply your own aligned `before.png` and `after.png`). The supplied Kopi Ria worked example and rendered video are kept in private local preview storage, outside Git.

## Formats

The user may choose one or several of the following. If they don't say, ask once. In unattended runs, use 9:16.

| Format | Size | Layout |
|---|---|---|
| 9:16 Vertical | 1080x1920 | title band at top, subject below, text clear of the top 220 px and bottom 380 px app UI |
| 4:5 Portrait | 1080x1350 | title band at top, subject below |
| 1:1 Square | 1080x1080 | short title band at top, subject below |
| 16:9 Landscape | 1920x1080 | text column on the left, subject on the right half |

`--format all` renders all four. **Template demo / sample videos are shown in 16:9 Landscape.**

Source images of any aspect work. The subject is fitted into each format's subject area, and plain backgrounds are extended past the photo edges by replicating the edge, blurring it more with distance and adding matching grain. This only looks right for plain studio, wall or sky backgrounds. If a person, a busy scene, or a hard object touches the edge that would be extended, crop or pick a format that needs no extension. **Never extend pixels over people.**

## The edit (fixed structure, 96 BPM, every cut on the beat)

| Time | Scene | Title slot | Sound |
|---|---|---|---|
| 0.00 | BEFORE, slow push-in | 1, e.g. "Easy to *miss.*" | soft, dark pad |
| 2.50 | Light-sweep wipe across the subject, angled like the design (`wipe_slope`), with a zoom punch and a flash | none (text changes) | riser + whoosh |
| 3.13 | AFTER, push toward `after_focus`, 2 callouts pop in at 4.38 s and 5.00 s | 2, the same line with one word swapped: "Easy to *spot.*" | impact, then the beat drops |
| 6.25 | Compare slider: before on the left, after on the right, BEFORE/AFTER tags | 3, what changed, e.g. "Bigger *logo.*\nBolder *colours.*" | swish on each move |
| 10.00 | Splits apart into side-by-side (auto-skipped if the subject is too wide) | 4, a question: "Which one would you *grab?*" | whoosh |
| 12.50 | Push into the AFTER end card | 5, the benefit: "Easier to spot\non the *shelf.*" | whoosh + chime |
| 15.63 | end | | low note, music fade |

Editor rules the script already follows, and that you must not break when editing it:

- The hook is the title pair 1 to 2: **the same sentence with one word swapped**. Write it that way.
- Every text change sits on a scene change. Text enters with a fade and rise, staggered per line. There are no exit animations except at scene changes.
- One emphasis colour per line, marked with `*word*`. `em` picks `muted` (for the before line), `accent`, `accent2` (default).
- Callouts: at most 2, 2 words each, and each points at the real feature on the AFTER image.
- Music is generated, beat-matched and mastered to about -14 LUFS / -1.5 dBTP. It is royalty-free by construction. If the user wants a trending track, they add it in the platform at upload.

## Copy rules

- **Use only facts in the user's description.** Don't add claims such as "same great taste", prices, sales figures or awards that the user didn't state.
- Headlines: 2 to 4 words per line, at most 2 lines. Kicker: 1 to 5 words, uppercase is automatic.
- The title 4 question is optional. Use one the viewer can answer by looking.

## Workflow

1. **Check the inputs.** Both images must be the same framing, which the wipe and slider need. If they're not, tell the user and ask for aligned images, or align them first by cropping/scaling to the same subject box.
2. **Analyze** (prints the subject box, after-image colours and layout warnings):
   ```bash
   python3 scripts/before_after.py analyze job.json --format 9:16
   ```
3. **Write `job.json`**, starting from `examples/job.json`:
   - `colors`: `accent` = the after design's main colour, `accent2` = its pop colour (from analyze; darken it if it's hard to read on the background), `ink` = dark text, `muted` = greyed before-word, `light` = pill text.
   - `callouts[].point`: source-image px of the feature (view the after image, and point to the edge of the feature, not on top of lettering). Optional `side` (left/right) and `label_dy`.
   - `after_focus`: source px the AFTER push-in drifts to (usually the logo).
   - `subject_box`: only if auto-detection is wrong (`[x0, y0, x1, y1]` source px).
   - `tags`: defaults to `["BEFORE", "AFTER"]`. Translate when the copy isn't English.
4. **Stills check.** Always view the sheet before rendering:
   ```bash
   python3 scripts/before_after.py stills job.json --format 16:9
   ```
   Look for: text overlapping the subject, callout pills off-frame or covering the subject, a visible seam in extended background, the slider handle covering a key feature.
5. **Render:**
   ```bash
   python3 scripts/before_after.py render job.json --format 9:16      # or 4:5, 1:1, 16:9, all
   ```
   Output: `<output stem>_<format>_<WxH>.mp4`, 30 fps, H.264 CRF 16, AAC 192k. A render takes about 2 to 3 minutes per format.
6. **Verify:** pull frames at 2.9, 4.8, 7.3, 10.8 and 13.8 s, plus the loudness summary (`ffmpeg -af loudnorm=print_format=summary`).
7. **Deliver** the file(s). If a folder on the user's computer is connected, save them next to the source images. Say in one line what the reel shows and which formats were made.

## Requirements

Python 3 with numpy, scipy, Pillow, soundfile (`pip install soundfile --break-system-packages` if it's missing), ffmpeg, and Inter fonts at `/usr/share/fonts/opentype/inter/`. If the fonts are missing, download Inter from the google/fonts repo and change `FD`.

## SuperAgentK integration

Every new starter `before-after` plan attaches a version-1 `before_after_reel` configuration. `editor/before_after_reel.py` resolves only registered asset keys, normalises EXIF orientation, checks matching aspect ratios, and calls this compositor on the server. It then reuses the existing logo overlay, audio normalisation, MP4 verification, download and approval flow. The local content form already asks for formats; unattended requests default to 9:16.

For arbitrary client photos, use the full image as `subject_box` and `background_mode: solid`. Never automatically replicate edges over people or guess feature callout coordinates. The adapter omits optional callouts. Human-reviewed studio examples may retain this script's edge extension and explicit subject/callout coordinates. The app uses generic translated one-word-swap hooks, the client's supplied short change description, and their CTA, with no invented benefit. Fixed music/scene timings remain unchanged; shorter revisions need a different template. Production jobs generate a contact sheet before encoding and retain human review before publishing under the existing approval policy. During development, inspect that sheet and decoded output frames before accepting renderer changes.

The compositor has been adapted to use the configured FFmpeg executable, bundled OFL-licensed variable Inter (or an explicit client/CJK font), safe solid padding and identical-image bounds. These portability changes do not change the reveal/slider/edit structure. Install the dependencies from `editor/reel-requirements.txt`.
