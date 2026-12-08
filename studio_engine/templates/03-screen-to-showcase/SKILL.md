---
name: screen-to-showcase
description: Turn screen recordings or screenshots of apps, dashboards or demos into a showcase video with tilted 3D device cards, magnifier callouts, stat stickers and auto-blur of money and names. Use for demo days, app launches and "what we built" posts.
---

# Screen to showcase

**Makes:** a hook wall of screens, then one scene per project or feature, then a CTA. Each project scene has:
- the real recording in a browser or laptop frame, tilting toward the viewer
- a title plate: number, name, who built it, one line
- a stat sticker that pops on the beat
- a magnifier lens zooming into one key detail

**Sample:** Lee's Frozen Food demo day · 16:9 · 30s · upbeat · anime · browser → `sample.mp4`

## Input
- **Required:** screen recording(s) (mp4/mov/webm) **or** screenshots, and one line per project (or the transcript/slides to take it from)
- **Optional:** builder names, URL to show in the address bar

## Chips
- Global chips: see `../../ENGINE.md`
- **Device:** browser (built) · laptop (built) · phone (use for vertical recordings: same `device()`, portrait ratio)
- **Callouts:** minimal (sticker only) · busy (sticker + magnifier lens)
- **Auto-blur:** on by default. Blurs money amounts, customer names, staff names, emails and phone numbers.

## Steps
1. **Find the shared screen**, then crop away the meeting UI and floating self-view tiles.
   - Detect the content box per moment.
   - Dark apps need a manual or edge-based check.
2. **Pick a window per project:** 4.6s where the screen is **still or meaningful**. Detect scrolling with frame-difference.
   - Prefer a static window.
   - If the page scrolls into sensitive data, freeze on the last safe frame (`--freeze`).
3. **Auto-blur:**
   - OCR each window. Any `RM`/`$`/currency + number, account numbers, emails, phones and person names in tables get a blur box.
   - Boxes may be time-ranged. Charts keep their shapes, and their value labels get blurred.
   - Run `engine/frames.py <video> <dir> --ss --dur 4.6 --crop … --blur '[…]' --freeze …`
4. **Write the copy** for each item:
   - `title` (≤ 4 words)
   - `by`
   - `line` (≤ 10 words, what it does, from the screen or speaker only)
   - `stat` (≤ 4 words, a count or ratio, never money)
   - `focus.box` + `focus.label` (the most impressive visible detail)
5. **Trim to the Length chip:** 15s = 2 items · 30s = 5 · 60s = 10. Then render, QA, and write the captions.

## Content schema
```json
"content": {"device": "browser", "callouts": "busy", "autoBlur": true,
  "hook": {"kicker": "", "title": ""},
  "items": [{"frames": "dir", "n": 138, "w": 1100, "h": 514, "title": "", "by": "", "line": "", "stat": "", "url": "",
             "focus": {"box": [x, y, w, h], "label": ""}}],
  "cta": {"head": "", "sub": "", "logo": ""}}
```

## Scene rules
- **Hook:** 4 device cards fly in, a half-beat apart; the title pops word by word.
- **Items:**
  - The card side alternates. The card turns from 24° to 8° over the scene with a slow float.
  - The plate slides in from the outer edge.
  - The sticker pops on beat 2 and pulses on every beat.
  - The lens pops on beat 4 at the card's outer lower corner, clamped inside the frame, with its label under it.
- **The recording plays inside the card** at real speed. Never speed it up past 1.5×, never reverse it.
- **CTA:** for a training provider the CTA is the course; for a product, the product.

## Never
- Show exact money, customer or staff names unless the user turns Auto-blur off.
- Invent a UI state, number or result that is not in the recording.
- Cover the screen's key area with the plate or lens.

## QA
- No sensitive value is readable at 100% zoom on any frame (check stills at each item's start, middle and end).
- No meeting UI or self-view tile is visible.
- The lens and its label are fully inside the frame.
- Loudness is −14 LUFS.
