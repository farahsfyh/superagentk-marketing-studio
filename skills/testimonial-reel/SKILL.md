---
name: testimonial-reel
description: Turn 1-3 genuine customer quotes plus 1-3 photos and the Brand profile into a 16:9 testimonial video, with each quote written in beside a photo, a branded end card and music. Use for "testimonial video", "customer quotes video", "what our customers say".
---

# Testimonial quotes (16:9)

The inputs are the **Brand profile**, **Customer quote 1** (required), quotes 2–3 (optional), and 1–3 photos. You return a calm 16:9 video:

1. A short brand intro ("In their words").
2. One scene per quote. The photo fills half the frame, alternating left and right. A large quote mark appears, then the quote is written in word by word, followed by the attribution and a "1 / 3" counter.
3. An end card built from the Brand profile.

Every change lands on the beat of a soft 96 BPM bed.

Script: `scripts/testimonial_reel.py`. Fonts: `fonts/` (Cormorant Garamond, OFL). Worked example: `examples/aitraining2u-testimonials.json` + `examples/brand-profile-aitraining2u.json` (3 photos, 3 quotes, 32.5 s).

## The quotes are sacred

- **Use each quote exactly as supplied:** same words, same punctuation, same language. Never shorten, translate, "fix" or add to a quote. If a quote is too long to read on screen (about 30+ words), ask the user for a shorter genuine one. Don't trim it yourself.
- **Never write a quote, and never fill an empty quote field.** An empty optional field means that scene doesn't exist.
- **Attribution (`by`):** a name or role only if the user gave it. Otherwise use a neutral label that fits the Brand profile's audience ("Participant" for training, "Customer", "Guest", "Patient"). Never invent names, job titles or company names.
- **Photo pairing:** a quote shown next to a close-up of one person reads as that person's words. Pair quotes with the photos the user assigned. If a quote sits beside a recognisable person who may not be its author, tell the user in one line so they can swap photos or confirm.
- The user is responsible for permission to publish. Don't add "verified", star ratings or review counts.

## Brand profile → video

| Brand profile field | Used for |
|---|---|
| Business name | intro kicker; end card if there's no logo |
| Default language | intro title language: "In their words" / "Kata mereka" / "他们的心声". Quotes stay in their original language |
| Tone | pacing only (Playful/Bold → `title` can be livelier; Premium/Professional → keep the default) |
| Default call to action | end-card line (skipped if blank) |
| Business claims | the first claim becomes the outlined chip on the end card (e.g. "All courses HRD Corp 100% claimable") |
| Contact: website, WhatsApp, phone, email | contact line on the end card (blank fields are skipped) |
| Logo | end card (transparent PNG; trim margins first) |
| Font | `Clean sans`, `Display bold`, `Modern sans`, `Friendly sans`, `Editorial serif`, `Classic serif`, `Chinese sans` → mapped font files (see `FONT_MAP`) |
| Background / Text / Accent colour | ground, ink, quote-mark and accent colour (`accent_2` optional, for the gradient end) |

Leave a field blank rather than guessing. If WhatsApp or the CTA is missing, the end card still works. Mention in one line that adding them to the profile will show them.

## Photos

- 1–3 photos map to the quotes in order. With fewer photos than quotes, photos repeat with a tighter crop.
- For each photo set `focus` [x, y] in source px (faces, or the action) and optionally `zoom` (1.0–1.4). The photo fills a 1060x1080 half, so portrait and landscape photos both work. Check that faces stay in frame on the stills sheet.
- Text never sits on the photo.

## Workflow

1. Copy the quotes word for word into `job.json`, and confirm which photo goes with which quote.
2. Fill `brand_profile` (inline object or a path to a JSON file using the example's field names), `photos` [{file, focus, zoom?}], `quotes` [{text, by?}], `default_by`, and `title` (intro title in the profile's language).
3. `python3 scripts/testimonial_reel.py stills job.json` and look at the sheet: faces in frame, quote wrapping (at most 6 lines; the font shrinks if needed), end card.
4. `python3 scripts/testimonial_reel.py render job.json`. Output: 1920x1080, 30 fps, H.264 + AAC, about -14 LUFS. Length = 2.5 s intro + about 7–9 s per quote (scales with word count, snapped to beats) + 3.75 s end card.
5. Check one frame per quote after the words have finished. If a folder on the user's computer is connected, save the video next to the photos. Tell the user in one line what it shows, plus any pairing or permission note.

## Requirements

Python 3 with numpy, scipy, Pillow and soundfile, plus ffmpeg and the Inter fonts at `/usr/share/fonts/opentype/inter/` (Poppins, Caladea and Noto Sans CJK are used if the profile font asks for them).


## SuperAgentK integration

Every new starter `testimonial-quote` generation/revision uses `editor/testimonial_reel.py`. Quote text and matching optional `by_1`–`by_3` attribution are read directly from inputs, independent of AI copy. Empty optional quotes create no scene; blank attribution uses a localized neutral Customer label. Quotes retain words, punctuation and language, including literal asterisks. Language revisions affect surrounding titles only; shortening/translation requests are rejected. Obtain a shorter genuine quote from its author instead. The app accepts up to 30 words / 300 characters, including at most 90 Chinese characters, per quote; total reading time must fit 90 seconds.

1–3 photos map cyclically to nonempty quotes in input order, with no extra unused photos. The permission checkbox explicitly confirms publication rights and portrait/author pairing; use product/place/context photos if a person is not the author. The API's `permission: true` carries the same confirmation for this template. Photos are fully contained without subject crops or zoom; text occupies the opposite half. Custom fonts and CJK detection preserve the original quote language even when the brand language is English.

The original 96 BPM score and reading-time formula are retained; segment boundaries are rounded to the nearest 30 fps frame (at most half a frame from a beat). The intro is 2.5 seconds, followed by one reading segment per quote and a roughly 3.75-second end card. Real profile CTA/contact/first claim are optional; no sample defaults, invented ratings or verification badges. The real prepared transparent logo is overlaid by the compositor on the end card. Native 16:9 is fitted as a complete composition into other output ratios.

Bundled Cormorant/Inter font fallbacks replace Linux-only assumptions. Additive version-1 `testimonial_reel` timeline config; no state migration, package or key. The recipe permits six fields only for this template (three quotes and three optional attributions). `examples/job.json` is a placeholder; supplied example assets/config/video stay private and can be installed with `--template-previews`.
