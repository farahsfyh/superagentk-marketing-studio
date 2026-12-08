---
name: talking-head-remix
description: Turn one selfie or talking-head video into a punchy short. Cuts pauses, fillers and stutters, adds jump-cut punch-zooms on the face, word-by-word captions, keyword pop-up cards with emoji, a hook title, a lower third and a CTA. Use for founder clips, trainer tips and testimonials.
---

# Talking-head remix

**Makes:** the speaker's best 15–60s, edited tight. Every pause and "uh" is gone. Every cut alternates wide and punch-in framing on the face. Words light up as they are spoken, and key ideas pop up as cards.
**Sample:** Lee's Frozen Food participant (HR & Operations Manager) · 9:16 · 30s · upbeat · corporate · punchy · emoji on → `sample.mp4`

## Input
- **Required:** one video of one person talking (phone selfie, interview, webcam)
- **Optional upload:** images to pop up on keywords (product, screenshot, logo). Used instead of emoji cards.

## Chips
- Global chips: see `../../ENGINE.md`. Length sets the target cut length; the content decides the exact length.
- **Caption style:** bold pop (built: white, heavy black stroke, active word in brand colour) · clean (no stroke) · boxed
- **Cut pace:**
  - punchy: zoom bump and micro-flash on each cut, wide/punch alternation
  - natural: no bump, gentler zooms
- **Emoji:** on · off. Off = text-only cards.

## Steps
1. **Transcribe** with word timestamps, using an ASR fitted to the language. For Malay or Mandarin, caption in the original words and translate per the Language chip.
2. **Pick the story:**
   - hook line (the strongest concrete claim)
   - 3–6 supporting lines (each names something concrete)
   - closer (recommendation or result)
   - Drop the interviewer's questions, greetings and thank-yous.
3. **Cut list:**
   - Phrase in-point = first word start − 60 ms.
   - Out-point = first 80 ms of silence after the last word (energy below the noise floor + 10 dB), capped at +0.7 s.
   - Cut out "uh/um" and stutters mid-phrase. Clamp so phrases never overlap.
   - Frame-round every cut and keep each cut's own audio, with 30 ms fades.
   - **Check every out-point by ear or ASR. Never clip a word.**
4. **Find the face** centre per cut (face detector, or a manual pick on a frame grid), then set zoom:
   - Hook, key claims and the closer = punch.
   - The rest = wide.
   - The image is always clamped to cover the frame.
5. **Fix the captions:**
   - ASR mistakes for product names ("clot/cloud" → Claude), "site" → side, and so on.
   - Drop stutter repeats ("they they").
   - Chunks ≤ 3 words; break at punctuation and at wide/punch cut changes.
6. **Pop-ups:** 4–7 keyword cards (emoji + ≤ 3 words), timed to the spoken word, alternating sides and held 1.7 s.
7. **Hook title** (≤ 6 words) for the first 2.6 s; lower third (role, organisation) from 0.4 to 3.4 s; CTA card at the end.
8. **Render**, then QA the speech: re-transcribe and compare with the captions.

## Content schema
```json
"audio": [{"file": "cut.mp4", "t0": 0, "dur": 30.57, "gain": 1}],
"content": {"frames": "dir", "n": 917, "hook": "", "who": {"name": "role or name", "role": "organisation"},
  "segments": [{"t0": 0, "d": 1.4, "face": [x, y], "zoom": "punch|wide"}],
  "words": [{"w": "So", "t": 0.05}], "captionWords": 3,
  "pops": [{"t": 1.77, "emoji": "🧠", "label": "Claude as advisor", "hold": 1.7}],
  "cta": {"head": "", "sub": "", "url": ""}}
```

## Rules
- **Never change what the person said.** Cuts may join phrases, but never into a claim they didn't make. Captions show the words as spoken (fillers removed).
- **Name or role:** the lower third uses the role unless the user confirms the spelling of the name.
- **Faces:** keep the full head in frame. No captions or pops across the eyes or mouth.
- **Music** sits 16 dB under the voice and ducks while they talk.

## QA
- Re-transcribe the output: no clipped word at any cut and no filler left.
- Captions are in sync (±100 ms).
- The face stays inside the frame on every cut.
- Loudness is −14 LUFS.
