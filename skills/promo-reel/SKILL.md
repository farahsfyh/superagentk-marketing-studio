---
name: promo-reel
description: Turn 1-4 photos plus three fields (What is the offer? Offer date. How should customers claim it?) into a 15.5s 16:9 promo-offer video with a voucher reveal, date chips, claim steps and music. Use for "promo video", "offer video", "sale/voucher announcement video".
---

# Promo offer reel (16:9)

The user picks 1 to 4 photos and fills three fields. You return a 15.5-second 16:9 promo video. The layout is a copy column on the left and a photo column on the right. A ticket-style voucher slides over the seam and its amount counts up to land on the beat, then come the date chips and numbered "how to claim" steps with a CTA button. Act like a professional editor: one idea per scene, cuts on the beat, and real numbers only.

Script: `scripts/promo_reel.py`. Fonts: `fonts/` (Cormorant Garamond, OFL). Portable configuration: `examples/job.json` (supply your own photos and facts). The Show Unit worked example and reference media are stored privately, outside Git.

## Inputs → job fields

| User field | Becomes |
|---|---|
| **What is the offer?** | `offer.amount` (the number, e.g. "RM5,000", "20%", "FREE"), `offer.label` (what it is, e.g. "Furnishing voucher"), `offer.condition` (the terms, word for word), and the hook question in `hook.headline` |
| **Offer date** | `hook.kicker`, `date.headline`, `date.chips` (weekday + date, worked out with a calendar, never guessed), `claim.fine` |
| **How should customers claim it?** | `claim.steps` (1–3 short steps, keyword in `*bold*`), `claim.cta` (the exact action, e.g. `WhatsApp "SHOW UNIT"`) |
| Photos (1–4) | Photo slots: 1 → [1,1,1,1], 2 → [1,2,1,2], 3 → [1,2,3,3], 4 → [1,2,3,4] for hook / offer / date / claim |

Brand name, logo, phone number and website are **not** fields in this template. Never invent them. If the user wants them in the video, ask and add them to `claim.fine` or the CTA text.

## Copy rules (strict)

- **Use only facts in the three fields.** Keep the offer terms (`condition`) in the user's own words, shortened only by removing filler. Never add "limited units", "while stocks last", "only", prices, percentages or deadlines the user didn't give.
- Hook: a question or short line that names the product from the offer field ("Looking at a *three-bedroom* home?"). At most 3 lines of about 3 words.
- `*emphasis*` makes headline words italic in the accent colour, and step keywords bold.
- Amounts with digits count up (RM0 → RM5,000). Text amounts ("FREE") just appear. Keep `amount` short (8 characters or fewer reads best); the font shrinks automatically if it's longer.
- Work out weekday chips with a calendar (e.g. `python3 -c "import datetime;print(datetime.date(2026,12,19).strftime('%a'))"`).

## Photo order and framing

- Slot 1 (hook): the hero exterior or product shot. Slot 2 (offer): what the offer is about (interior, product in use). Slot 3 (date): a calm detail shot (keys, packaging, signage). Slot 4 (claim): people being helped or the place they'll visit.
- `focus` [x, y] in source px for each photo. The column is about 1060x1080, so portrait photos are cropped vertically: aim the focus at faces or the subject. Text never sits on photos. The voucher card overlaps only the left edge of the slot-2 photo, so keep faces away from that edge in slot 2.

## Theme

`background`, `ink`, `sub`, `accent` (headline italics, step numbers, the first chip), `card` (voucher and CTA fill), `on_card`, and `gold` (2–3 colour gradient for the amount and voucher trim). Take them from the photos or the brand. The defaults are warm cream, espresso and gold, which suit property, F&B and lifestyle.

## Workflow

1. Read the three fields and look at every photo. List the facts you may use.
2. Write `job.json` from the example: `images` (with focus), `theme`, `hook`, `offer`, `date`, `claim`, and keep the raw fields under `context`.
3. `python3 scripts/promo_reel.py stills job.json` and look at the sheet. Check that nothing overlaps the photo column, steps wrap cleanly, the amount fits the voucher, and faces are in frame.
4. `python3 scripts/promo_reel.py render job.json`. Output: 1920x1080, 30 fps, 15.5 s, H.264 + AAC, about -14 LUFS, in about 2 minutes.
5. Check frames at 1.8, 5.2 (the voucher has landed), 8.5, 12 and 15.2 s. If a folder on the user's computer is connected, save the video next to the photos. Tell the user in one line what it shows, and say that a phone number or brand name can go in the fine print if they send it.

## Timeline (fixed, 120 BPM)

| Time | Scene | Motion | Sound |
|---|---|---|---|
| 0.0 | Hook | photo column wipes in; headline rises in | groove starts (kick from beat 3) |
| 3.0 | Offer | new photo slides up; voucher swings in, amount counts up and lands on beat 10 (5.0 s) with a light sweep | whoosh, ticks, chime |
| 7.0 | Date | photo slides up; date headline; chips pop on the beat | pops |
| 10.0 | Claim | photo slides up; numbered steps on alternate beats, then the CTA button pulses on the beat | pops, final hit |

When a slot repeats a photo (1–3 photos), there is no slide; that photo keeps one continuous push-in instead.

## Requirements

Python 3 with numpy, scipy, Pillow (raqm for lining figures) and soundfile, plus ffmpeg and the Inter fonts at `/usr/share/fonts/opentype/inter/`.

## SuperAgentK integration

Every new Promo offer generation/revision attaches version-1 promo_reel through editor.promo_reel. Use only the client's explicit offer, featured date and claim instructions. Preserve the full offer terms, codes, qualifiers and selected photo order. Ambiguous or absent amounts get a neutral Offer label; do not infer discounts from product numbers. The existing single-date picker yields one calendar-checked weekday chip; only human-reviewed jobs with explicit ranges may show multiple days. Keep the fixed 15.5-second beat edit.

The local form defaults to native 16:9. Other ratios contain the full landscape composition. For arbitrary client photos safe_fit contains the complete picture and keeps ticket shadows, captions and CTA out of the photo column. Client condition text is fitted in full, not silently truncated. plain_copy treats claim codes as literal data, so an asterisk is not lost to emphasis markup. The human-reviewed sample keeps its original photo crops and supplied range.

The script has UTF-8/configured FFmpeg support, bundled OFL Cormorant/Inter and fontTools lining figures for Windows without RAQM. CJK/client font overrides are supported. The server keeps a preflight sheet, synthesises the original 120 BPM soundtrack locally and reuses the existing audio normalisation, logo pipeline, export validation, approval and queue services. No new paid service is required. Inspect preflight and decoded frames before accepting renderer changes. Install editor/requirements.txt.
