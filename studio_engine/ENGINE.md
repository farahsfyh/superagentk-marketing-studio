# Brand Video Studio — shared engine (read before any template SKILL.md)

Every template = **content JSON → `template.html` → `engine/rec.py` → MP4**.
An LLM step writes the content JSON from the user's input; the renderer never invents facts.

## Folder
```
engine/base.js     chips → layout tokens, scenes, transitions, background, brand pill, captions, music markers, SFX
engine/base.css    fonts + one block of tokens per Style chip
engine/rec.py      Playwright frame renderer + audio mix (music + SFX + speech) → MP4
engine/music.py    original music bed, arranged to the video's scene markers (no samples, no licences)
engine/whoosh.wav  transition SFX
templates/NN-name/ template.html · SKILL.md · sample.json · sample.mp4
assets/            fonts, brand assets used by the samples
```
Run: `python3 engine/rec.py templates/<t> <content.json> out.mp4` · stills: `… out_dir --still 1.5 4 9`

## Chips (same on every template)
| Chip | Values | What it changes |
|---|---|---|
| Size | 9:16 · 1:1 · 4:5 · 16:9 | canvas (1080×1920 · 1080×1080 · 1080×1350 · 1920×1080); `ORI` = portrait / square / landscape drives every layout; 1rem = 10px × min(W,H)/1080 |
| Length | 15s · 30s · 60s | number of story beats / scenes the template keeps (content may hold more than it uses) |
| Tone | funny · bold · heartwarming · dramatic | the **copy** the LLM writes + music mood (funny → quirky) |
| Pace | chill · upbeat · hype | BPM 90 / 112 / 128 · transition fade / gradient swipe / whip-blur + flash · shot length in beats |
| Style | flat · clay · anime · comic · corporate | fonts, corner radius, outlines, shadows, background generator (see base.css + `bg()`) |
| Language | en · ms · zh · bilingual | `L({en, ms, zh})` picks the text; bilingual = English + second line |
| Music | auto · upload | auto: `MUSIC.mood` (house / quirky / lofi) from tone+pace; upload: replace the bed, keep SFX |

Pace → mood: chill = lofi · funny = quirky · everything else = house. Override with `"music": "house"` or `false` (silent bed).

## Rules every template follows
- **Frame 0 is the thumbnail**: hook text + finished art visible at t=0 (no blank first frame).
- **Everything lands on the beat**: scenes are measured in beats, never seconds. Scene starts = music drops; `musicBreak` scenes drop the drums.
- **One idea per scene**, one call-to-action card at the end, brand pill on every scene except hook/CTA.
- **Real assets only**: product photos, screenshots, photos and logos come from the user's upload or their website. Never generate fake UIs, numbers or quotes.
- **Privacy**: money amounts, customer names and staff names in screen content are blurred unless the user turns "Auto-blur" off.
- Text never overlaps the brand pill; keep 6rem side margins; titles ≥ 6rem, body ≥ 3rem.
- Audio: −14 LUFS, peak ≤ −1.5 dBTP; music sits 16 dB under any speech and ducks while someone talks.
- Always deliver: MP4 + long caption + short caption (≤ 280 chars, counted).

## Content JSON (common head)
```json
{ "template": "…", "size": "9:16", "length": "30s", "tone": "funny", "pace": "upbeat", "style": "flat", "lang": "en",
  "brand": {"name": "", "primary": "#", "secondary": "#", "ink": "#", "bg": "#", "card": "#", "on1": "#", "logo": "path", "logoBg": "#fff"},
  "source": "url or file the content came from",
  "content": { … template specific … } }
```
Brand comes from the app's Brand profile; the user never types colours.

## Adding a template
Copy a template folder, keep `scene(nbBeats, build, run, opts)` + `finalize()`, push SFX with `SFX.push({t, type})`
(types: whoosh · soft · pop · ding · tick · buzz · boom · sparkle).
