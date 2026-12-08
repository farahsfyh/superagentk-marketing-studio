#!/usr/bin/env python3
"""Automatic layout QA for a from-scratch composition (or any template).
usage: qa.py <dir with template.html> <render.json> [--every 0.5] [--sheet out.jpg]
Renders the page at regular times and checks every visible text element:
  - inside the frame (2 px tolerance)
  - not overlapping another visible text element
  - font size ≥ 2.2rem at the current size (readable on a phone)
Prints a JSON report; exit code 1 if anything fails. --sheet writes a contact sheet for a vision review pass."""
import sys, os, json, asyncio
from playwright.async_api import async_playwright
SIZES = {'9:16': (1080, 1920), '1:1': (1080, 1080), '4:5': (1080, 1350), '16:9': (1920, 1080)}
CHECK = r"""(t) => {
  render(t);
  const U = STUDIO.U, W = STUDIO.W, H = STUDIO.H, out = [];
  const vis = e => { let o = 1; for (let n = e; n && n !== document.body; n = n.parentElement) { const cs = getComputedStyle(n); if (cs.display === 'none' || cs.visibility === 'hidden') return 0; o *= parseFloat(cs.opacity); } return o; };
  const els = [...document.querySelectorAll('#stage *')].filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
  const boxes = [];
  for (const e of els) {
    const o = vis(e); if (o < .5) continue;
    const rg = document.createRange(); rg.selectNodeContents(e); const r = rg.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;   // real glyph box, not the element box
    const txt = e.textContent.trim().slice(0, 40), fs = parseFloat(getComputedStyle(e).fontSize);
    if (r.left < -2 || r.top < -2 || r.right > W + 2 || r.bottom > H + 2) out.push({ t, issue: 'off-frame', txt, box: [r.left, r.top, r.right, r.bottom].map(Math.round) });
    if (fs < 22 * U) out.push({ t, issue: 'too-small', txt, fontPx: fs });
    boxes.push({ e, r, txt });
  }
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j]; if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
    const ix = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), iy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
    if (ix > 6 && iy > 6) out.push({ t, issue: 'overlap', a: a.txt, b: b.txt });
  }
  return out;
}"""
async def main():
    d, cfgp = sys.argv[1], sys.argv[2]; cfg = json.load(open(cfgp)); W, H = SIZES[cfg.get('size', '9:16')]
    every = float(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else .5
    sheet = sys.argv[sys.argv.index('--sheet') + 1] if '--sheet' in sys.argv else None
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--allow-file-access-from-files"]); pg = await b.new_page(viewport={"width": W, "height": H})
        await pg.add_init_script(f"window.CFG = {json.dumps(cfg)};"); await pg.goto("file://" + os.path.abspath(os.path.join(d, "template.html")))
        await pg.evaluate("ready()"); total = await pg.evaluate("TOTAL"); issues = []; shots = []
        t = 0.0
        while t < total:
            issues += await pg.evaluate(CHECK, t)
            if sheet: await pg.evaluate("STUDIO.settle()"); shots.append(await pg.screenshot(type="jpeg", quality=70))
            t += every
        await b.close()
    if sheet and shots:
        from PIL import Image; import io
        tw = 200; th = int(tw * H / W); cols = 10; rows = (len(shots) + cols - 1) // cols
        S = Image.new("RGB", (cols * tw, rows * th))
        for i, s in enumerate(shots): S.paste(Image.open(io.BytesIO(s)).resize((tw, th)), ((i % cols) * tw, (i // cols) * th))
        S.save(sheet, quality=80)
    # collapse repeats (same issue + text) to first time seen
    seen, rep = set(), []
    for x in issues:
        k = (x['issue'], x.get('txt') or (x.get('a'), x.get('b')))
        if k in seen: continue
        seen.add(k); rep.append(x)
    print(json.dumps({"duration": round(total, 2), "checked_every": every, "issues": rep}, indent=1, ensure_ascii=False))
    sys.exit(1 if rep else 0)
if __name__ == '__main__': asyncio.run(main())
