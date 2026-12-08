---
name: from-scratch
description: Make a one-off brand video with no template, where the user defines everything (context, prompt, media) and the AI only enhances the prompt. Claude then builds a custom composition from that prompt on the shared engine and checks it automatically. Use when the user picks "Start from scratch" or says none of the templates fit.
---

# Start from scratch

**Makes:** a one-off video built exactly from the user's own context, prompt and media. **The user decides what the video is.** The AI only enhances the prompt (structure, timing, exact on-screen text, media placement, visual detail), shows every addition, then builds and checks the video.
**Sample:** Lee's potato range · 9:16 · 20s → `sample/`
- `request.json`: what the user gave (context, prompt, media)
- `enhanced_prompt.md`: the enhanced prompt, with AI additions marked [+]
- `render.json`: the content the composition reads
- `template.html`: the composition
- `sample.mp4`

**Does not touch the 7 templates.** It only reuses `engine/` as it is.

## Input
- **Context:** brand, who it's for, facts, tone, do/don't. Saved in the Brand profile and editable per video.
- **Prompt:** free text.
- **Media:** anything. Auto-tag each file as product, photo, screen recording, talking head, document, logo or music.
- **Chips:** Size · Length · Language only. The prompt decides tone, pace and style.
- **Optional:** a reference video or image ("make it feel like this").

## Steps
1. **Understand the material.**
   - Look at every image and video and transcribe speech.
   - Read documents and the brand website.
   - Write a **facts list**: the only claims allowed on screen, each with its source.
   - Prepare the media:
     - cut out products on white backgrounds (white → alpha, then crop)
     - blur money and names in screens (`engine/frames.py`)
     - pick still windows in recordings
2. **Enhance the prompt** (`enhanced_prompt.md`). The only creative step the AI takes:
   - **Keep:** everything the user wrote, as their intent. No new concept, story, offer or scene the user didn't ask for.
   - **Add only:**
     - size, length and language from the chips
     - scene order and timing to fit the length
     - exact on-screen text, taken only from the context facts, media names and the user's words
     - which media file goes where
     - concrete visual, motion and music detail that matches the user's own tone words
     - brand colours, fonts and logo
     - a CTA from the context, if the user's prompt has none
   - **Mark every addition [+]** so the user can see and remove it.
   - **If something essential is missing** and isn't in the context (e.g. which product, or the CTA), ask ONE inline question.
   - **Stop for the user's OK.** The user edits the enhanced prompt as text; that text is the brief from now on.
3. **Write the composition** (`template.html`):
   - Load `../../engine/base.css` + `base.js`.
   - Build every scene with `scene(beats, build, run, opts)`, then call `finalize()`.
   - All timing is in beats and comes from `B`; layout comes from `W`, `H`, `ORI`, `rem()` and `px()`.
   - Read all copy and media paths from `CFG.content` (`render.json`), never hard-coded, so scene edits and "Save as template" work.
   - Push SFX for key moments.
   - The first scene must show text or art at t=0 (thumbnail).
   - Pick the music mood with `CFG.music` (house · quirky · lofi) to match the pace.
4. **Check automatically, before the user sees anything:**
   - `python3 custom-from-scratch/qa.py <dir> render.json --every 0.5 --sheet qa.jpg` reports off-frame text, overlapping text and text too small to read, using the real glyph boxes.
   - Then a vision pass on `qa.jpg`: faces covered, unreadable contrast, empty frames, anything that contradicts the facts list or the do/don't rules.
   - Fix and re-check, up to 3 rounds. Stop and report if still failing.
5. **Render:** `python3 engine/rec.py <dir> render.json sample.mp4`. Target −14 LUFS, peak ≤ −1.5 dB (`engine/fixpeak.sh` if needed).
6. **Deliver:** the video, the long and short captions, and the approved enhanced prompt.
7. **Edits:** the user edits the enhanced prompt (or says "change scene 4 to …", which updates the prompt) → rebuild only what changed, re-run QA and render.
8. **Save as template:** blank out the content fields (`render.json` → a schema with blanks) and store `template.html` + schema + the sample under "My templates". From then on it behaves like the built-in ones.

## Rules
- **Only facts from the facts list.** No prices, health claims or cooking times unless the user stated them.
- **Real media only.** Never fake screenshots, numbers, reviews or people. Illustrations and shapes are fine.
- **The user's intent wins.** If an AI addition conflicts with the user's prompt or context, drop the addition.
- **Brand:** colours and logo come from the Brand profile; the do/don't rules are checked at the enhanced prompt and at QA.
- **Sandbox:** no network inside the composition. It loads only files from the job's media folder, the engine and fonts.
- **Engine:** never edit the engine or the 7 templates from this mode. If something new is needed, put it inside the composition.

## QA (must pass)
- `qa.py` returns no issues.
- The vision pass is clean.
- Frame 0 is a usable thumbnail.
- Every on-screen claim is in the facts list.
- Every scene matches the approved enhanced prompt; nothing extra.
- Loudness is −14 LUFS ±1.
