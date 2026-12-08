---
name: document-to-explainer
description: Turn an SOP, PDF, checklist, policy or webpage section into an animated step-by-step explainer, with numbered steps, icons, owner/deadline tags, a recap checklist and an optional bilingual second line. Use for finance, HR, ops and customer how-tos.
---

# Document to explainer

**Makes:** a title, then one scene per step, then a recap checklist that ticks off every step, then a CTA. Each step scene has a big number, an icon (or a real image from the doc), the step title, one line, and tags (who, when, how long).
**Sample:** AITraining2U "Get a free AI certificate in 4 steps" (from the 2026-in-review page's free courses section) · 4:5 · 30s · heartwarming · chill · clay · bilingual EN + BM → `sample.mp4`

## Input
- **Required, any one of:**
  - a PDF, Word file or image of a document
  - pasted text
  - a URL section
- **Optional:** images to use in steps (screenshots, forms, the certificate…)

## Chips
- Global chips: see `../../ENGINE.md`. Length sets the steps shown: 15s = 2 · 30s = 4 · 60s = 8. Group sub-steps if the doc has more.
- **Audience:**
  - new staff: "you" voice, who to ask
  - customers: benefits first
  - management: owner and deadline tags first, no how-to detail
- **Voiceover:** off (built) · on (TTS reads each step title + line; scene length follows the voice)
- **Language:** `bilingual` shows English plus a smaller second line (BM or 中文) on every text, including tags.

## Steps
1. **Parse the document** into an ordered list of steps. For each step keep:
   - action (verb first)
   - owner, if stated
   - deadline or timing, if stated
   - one supporting detail
   Never add steps or owners that are not in the doc.
2. **Compress:**
   - title ≤ 5 words, verb first ("Pick a free course")
   - line ≤ 12 words
   - tags ≤ 4 words each, max 2 per step
3. **Choose an icon per step.** Use an emoji in a clay bubble, or the real image when the doc has one (forms, screenshots, certificate).
4. **Translate** when the Language chip asks. Keep product, course and system names in English. Have a native speaker review before external use.
5. **Recap line:** the doc's main promise or rule in ≤ 6 words.
6. **CTA:** what to do next and where (URL, intranet path, who to contact).
7. **Render, then QA.**

## Content schema
```json
"content": {"kicker": {"en": "", "ms": ""}, "title": {"en": "", "ms": ""},
  "steps": [{"emoji": "📚", "img": "optional", "title": {"en": "", "ms": ""}, "line": {"en": "", "ms": ""}, "tags": [{"en": "", "ms": ""}]}],
  "recap": {"title": {"en": "", "ms": ""}}, "cta": {"head": {"en": "", "ms": ""}, "url": ""}}
```
Plain strings also work when the language is single.

## Scene rules
- **Motion:** elastic pop for the number and the icon, then the card rises; tags pop one by one. Chill pace = slower, softer motion. Hype = snappier `back` easing (swap `elastic`).
- **The recap is a checklist:** rows slide in, ticks pop with a *tick* SFX, one per row.
- **Text sizes:** no text under 3.4rem at 4:5/9:16. The second-language line is 74% of the main size.

## Never
- Change the order of a procedure.
- Invent owners or deadlines.
- Drop a safety or compliance step to save time. Go to 60s instead.

## QA
- Every step matches the doc wording.
- Translations are reviewed.
- Nothing overlaps the brand pill.
- The checklist count equals the steps shown.
