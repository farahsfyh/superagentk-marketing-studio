---
name: story-from-website
description: Turn a website link into a short animated cartoon story starring one real product (hero, problem, product saves the day, call to action). Use when a user picks "Story from your website" or pastes a URL and wants a fun promo, not a slideshow.
---

# Story from your website

**Makes:** a 15–60s cartoon mini-story. A relatable hero hits a problem, the brand's real product fixes it, payoff, CTA.
**Sample:** Lee's Frozen Food · 9:16 · 30s · funny · upbeat · flat → `sample.mp4`, `sample.json`

## Input
- **Required:** website URL
- **Optional upload:** product photos (better than site photos), logo (else from Brand profile)

## Chips
- Global chips: see `../../ENGINE.md`
- **Hero:** customer · staff · mascot
- **Setting:** night market (built) · café · office · home · kampung (add as art presets in `nightBg()`/`stall()` style)

## Steps
1. **Read the site.** Collect:
   - brand name
   - 1–3 real products, with **name + photo URL** exactly as on the site
   - 1–2 proof facts as the site words them (e.g. "Since 1962", "600+ product lines")
   - how people buy (WhatsApp, shop, link)
2. **Pick the product** that best fits a "rescue" moment, e.g. a food supplier rescuing a rush, or software rescuing a deadline.
3. **Write the story** in the Tone chip, as 7 beats, each ≤ 6 words on screen:
   1. `hook`: time + place
   2. `hook2`: normal day
   3. `twist`: something big happens
   4. `problem` + `problemBurst`: the problem, in 2–4 words
   5. `fix`: the one action the brand makes easy
   6. `rescue` and `products`: the product arrives
   7. `payoff`: 2 words + one badge
   - Then the CTA: how to buy + one proof fact + URL.
4. **Fill `content`** (schema below), then render.
5. **QA the stills** (checklist below), then write the long and short captions.

## Content schema
```json
"content": {
  "story": {"setting": "nightmarket", "stallName": "FRIES BROS", "chatName": "<brand>",
    "lines": {"hook": "", "hook2": "", "twist": "", "problemBurst": "", "problem": "", "chatMe": "", "chatThem": "", "fix": "", "rescue": "", "products": "", "payoff": ""},
    "productTag": "<proof fact>", "payoffBadge": "<emoji + short win>"},
  "products": [{"name": "<exact site name>", "img": "<site photo>"}],
  "cta": {"head": "<how to buy>", "sub": "<proof fact>", "url": "<domain>"}
}
```

## Scene map (6 beats each; CTA 8)
1. **Hook:** the setting; hero waves; two caption lines pop word by word.
2. **Twist:** a stranger arrives (here, an influencer goes LIVE); queue and viewer counters climb; hearts float.
3. **Problem:** a close-up of the empty thing (freezer, inbox…); a lonely sad object; the hero's shock face; a starburst. *Boom* SFX.
4. **Fix:** a phone chat, sent then a typing indicator then the reply. *Pop* and *ding* SFX.
5. **Rescue:** the brand vehicle or object enters fast with speed lines; the real logo rides on it.
6. **Products:** real product photos on white cards pop in on a sun-ray background; proof-fact chip.
7. **Payoff:** back at the first setting, now happy; confetti; win badge.
8. **CTA:** big brand logo, how to buy, proof fact, URL chip. The music end hit lands here.

## Rules
- **Real products and facts only:**
  - product names and photos are copied exactly from the site
  - proof facts are quoted exactly as the site says them
  - chat lines may be invented, but are about ordering, never prices
- **Characters** are generic, not real people: no celebrity, no named real influencer, no competitor.
- **Funny comes from the story** (the exaggerated queue, the one lonely fry), never from mocking a group.
- **Keep the brand's colours.** The style chip changes the treatment, not the palette.
- **Logo:** use the real file, never retyped. On a light logo set `logoBg` to the brand colour.

## QA
- Frame 0 shows the setting and the first caption.
- No caption covers a face or the logo.
- The product name on screen matches the site.
- The CTA URL is correct.
- Loudness is −14 LUFS.
