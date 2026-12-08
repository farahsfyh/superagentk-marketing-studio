---
name: quiz-drop
description: Turn a topic, URL or document into a "Myth or fact?" / "Guess the number" quiz video with a countdown, reveal, score and a comment-your-score ending. Use when the user wants engagement (comments) rather than a plain promo.
---

# Quiz drop

**Makes:** a hook burst, then 1–6 questions, then a score and comment ending. Each question runs: ask, options slide in, 3-2-1 countdown, reveal (the right answer turns green with a CORRECT! burst; the wrong ones shake and grey out), one-line explanation.
**Sample:** AITraining2U 2026 facts · 9:16 · 30s · funny · upbeat · comic → `sample.mp4`

## Input
- **Required:** a topic **or** a link **or** a document
- **Optional upload:** one photo per question, shown inside the question panel (add an `img` field)

## Chips
- Global chips: see `../../ENGINE.md`. Length sets the question count: 15s = 1 · 30s = 3 · 60s = 6.
- **Format:** mixed (default) · multiple choice · myth or fact · guess the number
- **Difficulty:** easy · tricky. Tricky uses closer decoys; never trick wording.
- **Reveal style:** burst (built) · stamp · confetti

## Steps
1. **Collect checkable facts** from the source, each with the exact wording that supports it. Every correct answer must be quoted or derivable from the source.
2. **Write the questions:**
   - Question ≤ 12 words; options ≤ 3 words.
   - Explanation ≤ 10 words, citing the fact ("Claude: 0 → 347 people in 7 months").
   - Mix formats; make the last one the easiest so people feel smart.
3. **Decoys:**
   - Plausible-but-wrong numbers, or obviously silly ones when Tone = funny ("Typing class").
   - Never a real competitor's name; never a false claim about someone else.
4. **Ending:** the score bait ("3 / 3 ?"), the comment call ("Comment your score 👇"), logo and URL.
5. **Render, QA, then write the captions.** The caption repeats the questions, *not* the answers ("answers in the video").

## Content schema
```json
"content": {"hook": {"title": "QUIZ TIME!", "sub": "3 questions. Keep score."}, "qLabel": "QUESTION", "correctWord": "CORRECT!",
  "questions": [{"type": "mcq|mythfact", "q": "", "options": ["", "", ""], "answer": 0, "explain": "", "img": "optional"}],
  "end": {"title": "3 / 3 ?", "ask": "Comment your score 👇", "url": ""}}
```

## Timing (beats per question = 10)
| Beat | What happens |
|---|---|
| 0 | Panel pops |
| 1.5 | Options slide in, alternating sides |
| 4, 5, 6 | Countdown 3, 2, 1 (a *tick* on each beat) |
| 7 | Reveal (*ding* + *sparkle*) |
| 7.6 | Explanation |

Viewers get about 3 seconds to answer at upbeat. Keep that gap at every pace.

## Rules
- **Every correct answer is true and sourced.** If a fact can't be verified, drop the question.
- **The answer position varies** across questions (not always C).
- **Text sizes (portrait):** question ≥ 7rem, options ≥ 6rem. Every option must fit on one line.
- **Language chip:** bilingual shows the second language under the question only, never under the options.

## QA
- Pause on every reveal frame and confirm the green option is the true one.
- Check the countdown digits land on the beat.
- Check the explanation is readable for ≥ 1.5 s.
