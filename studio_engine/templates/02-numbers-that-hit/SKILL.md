---
name: numbers-that-hit
description: Turn a page, sheet, report or pasted numbers into a beat-cut data video with kinetic counters, pictograms, charts and rankings. Use for year-in-review, monthly results, campaign wins or any "our numbers" post.
---

# Numbers that hit

**Makes:** each scene shows one number on the beat, as a counter, "X in Y" pictogram, column chart, ranking bars or "from → to" leap, then a CTA.
**Sample:** AITraining2U 2026 in Review · 1:1 · 30s · bold · hype · corporate → `sample.mp4`

## Input
- **Required, any one of:**
  - a link
  - a sheet (xlsx/csv)
  - a PDF report
  - pasted numbers
- **Optional upload:** photos (used behind the hook counter, one per beat)

## Chips
- Global chips (see `../../ENGINE.md`)
- **Highlight:** which number leads the hook (default: the biggest headline number)
- **Chart style:** columns · ranking · pictogram (sets which scene types are preferred)
- **Hide exact RM** (default on for internal or finance data): show %, ratios, counts or ranges; never exact currency amounts

## Steps
1. **Extract the numbers** that are stated in the source, each with its label and unit. Never compute new "facts" except simple, obvious ones (sums, X in Y from a stated pair), and say which ones you derived.
2. **Pick the hook number:** the biggest or proudest. Pick 3–11 more and map each to a scene type:
   - several small KPIs → `stats` (2–3 per scene)
   - a share → `ratio` (round to X in 10 only if the source supports it)
   - a time series → `columns` (highlight the peak)
   - categories → `ranking` (top 5)
   - growth from a start → `leap`
3. **Trim to the Length chip:** 15s = 3 scenes · 30s = 6 · 60s = 12, including the hook.
4. **Write the labels:** ≤ 5 words, plain English, units in the label ("classes delivered").
5. **Render, then QA:** check every number on screen against the source.

## Content schema
```json
"content": {
  "prefix": "",
  "hook": {"kicker": "", "value": 2000, "suffix": "+", "label": "", "sub": "", "photos": ["…"]},
  "beats": [
    {"type": "stats", "items": [{"value": 66, "suffix": "", "label": ""}]},
    {"type": "ratio", "kicker": "", "of_n": 7, "of_total": 10, "label": "", "sub": ""},
    {"type": "columns", "kicker": "", "title": "", "data": [["Jan", 140]], "highlight": "Nov", "callout": "", "note": ""},
    {"type": "ranking", "kicker": "", "title": "", "data": [["name", 374]]},
    {"type": "leap", "kicker": "", "from": 0, "to": 347, "suffix": "", "label": "", "sub": ""}
  ],
  "cta": {"head": "", "sub": "", "url": ""}
}
```

## Scene rules
- **Hook:** photo flashes, one per beat, darkened; the counter rolls from 0 and lands with a *boom*; the label follows.
- **Every number counts up and lands** (ease-out, about 0.9s). Never show a static number cold.
- **Columns:** the bars grow left to right, values pop above them, and the highlight bar gets a gradient plus a callout chip.
- **Ranking:** a race. The bars fill in order and the numbers roll with them.
- **Pictogram:** 10 icons pop one per third of a beat; the filled ones use the brand gradient.
- **CTA:** a headline, what's on the page, the logo on a white pill, and the URL.

## Never
- Exact RM, revenue, salary or customer amounts when "Hide exact RM" is on.
- Rounding that changes the claim. "2,022" may become "2,000+", but never "2,100".
- A number with no label.

## QA
- Each number on screen matches the source.
- Labels are ≤ 5 words.
- The hook number fits the width (`fit()`).
- Chart labels are readable at phone size.
- Loudness is −14 LUFS.
