---
name: recap-story-arc
description: Turn event or month photos and clips into a recap with a story arc (cold open, title, beat-cut montage, wall of faces with numbers, the best moment, next-event ending), on chip-chosen photo motion (Ken Burns, shake, film). Use for event recaps, month or quarter recaps and "upcoming event" teasers.
---

# Recap with a story arc

**Makes:** a recap that tells a story instead of a slideshow:
1. **Cold open:** one striking shot + one word.
2. **Title.**
3. **Montage:** 3-up panels or full frames, cut on the beat.
4. **Wall of faces:** group photos + the numbers.
5. **The moment:** one hero photo as a framed print.
6. **Next event or CTA.**

**Sample:** AITraining2U November 2026 · 16:9 · 30s · bold · hype · corporate · film motion → `sample.mp4`

## Input
- **Required:** event photos and/or clips (clips are muted, and their best 1–2 s are used like photos)
- **Optional:** the numbers (people, sessions…), the next event date, a short caption per photo

## Chips
- Global chips: see `../../ENGINE.md`
- **Music mood:** auto (from pace) · house · lofi · quirky · upload
- **Photo motion:**
  - kenburns: slow push and drift
  - shake: beat-hit camera shake
  - film: grain, light leaks, gate weave and a date stamp
- **Date stamp:** off · bottom-right (film only) · on the title
- **Ending:** CTA (default) · upcoming event (date + programme chips + "save the date"). This merges the old Countdown template.

## Steps
1. **Sort the photos:**
   - group shots → faces wall
   - action shots (laptops, hands up, speaker) → montage
   - one emotional or "full room" shot → cold open
   - best single moment → hero
   - Reject blurry, eyes-closed and duplicate shots.
2. **Orientation:**
   - Portrait photos go in 3-up panels on 16:9 (stacked on 9:16).
   - Landscape photos go full-frame.
   - Never stretch; always cover-crop around the people.
3. **Montage:** 3–6 frames, each `round(1.6 s / beat)` beats. Panels enter a third of a beat apart and alternate direction. Optional caption chip per frame (≤ 4 words, from the user or the photo's alt text).
4. **Numbers:** only stated figures ("280 people", "10 classes"). Count up and land.
5. **Next event:** only dates and programmes the user gave or the site states.
6. **Render, QA, then write the captions.**

## Content schema
```json
"content": {"motion": "film", "dateStamp": "NOV 2026",
  "open": {"photo": "", "text": "November."}, "title": {"kicker": "", "text": ""},
  "montage": [["p1", "p2", "p3"], ["landscape"]], "montageCaps": [""],
  "faces": ["group1", "group2", "group3", "group4"], "stats": [{"value": 280, "suffix": "", "label": "people"}],
  "best": {"photo": "", "ar": 0.75, "caption": "", "kicker": "The moment"},
  "next": {"kicker": "Next up", "when": "", "items": [""], "sub": "", "url": ""}}
```

## Rules
- **Real photos only.** No stock, no AI images, no face edits.
- **Faces stay whole:** crops keep heads in frame. Panel borders never cut through a face; reorder panels if they do.
- **One flash** on each montage cut (25%), never strobe.

## QA
- Every photo belongs to the event or month named.
- Numbers match the source.
- Faces are uncropped.
- The ending date is correct.
- Loudness is −14 LUFS.
