"""Render/inspect the supplied samples; artifacts stay in the private data root.
Run: python -m editor.source_qa <prepared sample root> <output root> [--matrix] [--videos]
"""

import argparse, asyncio, copy, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from playwright.async_api import async_playwright
from .source_templates import ROOT, GLOBAL

CHECK = r"""() => {
 const camera=[...document.querySelectorAll('.sc')].map(e=>[e,e.style.transform]);camera.forEach(([e])=>e.style.transform='');
 const W=STUDIO.W,H=STUDIO.H,pill=document.getElementById('brand'),p=pill&&pill.getBoundingClientRect();
 const visible=e=>{for(let n=e;n&&n!==document.body;n=n.parentElement){const s=getComputedStyle(n);if(s.display==='none'||s.visibility==='hidden'||Number(s.opacity)<.5)return false;}return true};
 const result=[...document.querySelectorAll('.sc *')].filter(e=>e.children.length===0&&/[\p{L}\p{N}]/u.test(e.textContent)&&!(e instanceof SVGElement)&&visible(e)).flatMap(e=>{
  const range=document.createRange();range.selectNodeContents(e);const r=range.getBoundingClientRect(),issues=[];if(r.width<1||r.height<1)return [];
  if(e.scrollWidth>e.clientWidth+3&&e.clientWidth>0)issues.push('text-overflow');
  if(r.left< -3||r.top< -3||r.right>W+3||r.bottom>H+3)issues.push('off-frame');
  if(p&&visible(pill)&&r.left<p.right&&r.right>p.left&&r.top<p.bottom&&r.bottom>p.top)issues.push('brand-overlap');
  return issues.map(kind=>({kind,text:e.textContent.slice(0,100),box:[r.x,r.y,r.width,r.height]}));
 });
 document.querySelectorAll('.sc img').forEach(e=>{if(visible(e)&&e.getBoundingClientRect().width>1&&(!e.getAttribute('src')||!e.naturalWidth))result.push({kind:'missing-media',source:e.getAttribute('src')});});
 camera.forEach(([e,t])=>e.style.transform=t);return result;
}"""


async def inspect(root, out, matrix, production=False):
    out.mkdir(parents=True, exist_ok=True)
    report = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            args=["--allow-file-access-from-files"]
        )
        for folder in sorted((root / "templates").iterdir()):
            if not (folder / "sample.json").exists():
                continue
            original = json.loads((folder / "sample.json").read_text(encoding="utf-8"))
            variants = (
                [(original["size"], original["style"])]
                if not matrix
                else [
                    (size, style)
                    for size in GLOBAL["size"]
                    for style in GLOBAL["style"]
                ]
            )
            for size, style in variants:
                cfg = copy.deepcopy(original)
                cfg.update(size=size, style=style)
                if production:
                    cfg.update(production=True, length="15s")
                w, h = {
                    "9:16": (1080, 1920),
                    "1:1": (1080, 1080),
                    "4:5": (1080, 1350),
                    "16:9": (1920, 1080),
                }[size]
                page = await browser.new_page(viewport={"width": w, "height": h})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                await page.add_init_script(
                    "window.CFG=" + json.dumps(cfg, ensure_ascii=False) + ";"
                )
                await page.goto((folder / "template.html").resolve().as_uri())
                await page.evaluate("ready()")
                scenes = await page.evaluate("SCENES")
                dest = out / folder.name / (size.replace(":", "x") + "-" + style)
                dest.mkdir(parents=True, exist_ok=True)
                for index, scene in enumerate(scenes):
                    for label, t in [
                        ("start", scene["start"] + 0.04),
                        ("middle", (scene["start"] + scene["end"]) / 2),
                        ("end", scene["end"] - 0.04),
                    ]:
                        await page.evaluate("(t)=>render(t)", t)
                        await page.evaluate("STUDIO.settle()")
                        issues = await page.evaluate(CHECK)
                        file = dest / f"{index+1:02d}-{label}.jpg"
                        await page.screenshot(path=str(file), type="jpeg", quality=60)
                        if issues:
                            report.append(
                                {
                                    "template": folder.name,
                                    "size": size,
                                    "style": style,
                                    "scene": index + 1,
                                    "at": t,
                                    "issues": issues,
                                    "image": str(file),
                                }
                            )
                if errors:
                    report.append(
                        {
                            "template": folder.name,
                            "size": size,
                            "style": style,
                            "errors": errors,
                        }
                    )
                await page.close()
                (out / "layout-report.json").write_text(
                    json.dumps(report, indent=2), encoding="utf-8"
                )
                print(
                    "INSPECTED",
                    folder.name,
                    size,
                    style,
                    "issue frames",
                    len(report),
                    flush=True,
                )
        await browser.close()
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--matrix", action="store_true")
    parser.add_argument("--videos", action="store_true")
    parser.add_argument("--production", action="store_true")
    args = parser.parse_args()
    os.environ["PYTHONPATH"] = os.pathsep.join(
        str(Path(v).resolve())
        for v in os.environ.get("PYTHONPATH", "").split(os.pathsep)
        if v
    )
    root = args.samples.resolve()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "engine", root / "engine", dirs_exist_ok=True)
    for folder in (ROOT / "templates").iterdir():
        shutil.copy2(
            folder / "template.html", root / "templates" / folder.name / "template.html"
        )
    if args.videos:
        for folder in sorted((root / "templates").iterdir()):
            if not (folder / "sample.json").exists():
                continue
            target = out / (folder.name + ".mp4")
            start = time.monotonic()
            with (out / (folder.name + ".log")).open("w", encoding="utf-8") as log:
                result = subprocess.run(
                    [
                        sys.executable,
                        str(root / "engine/rec.py"),
                        str(folder),
                        str(folder / "sample.json"),
                        str(target),
                    ],
                    cwd=root,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            print(
                "RENDERED",
                folder.name,
                "seconds",
                round(time.monotonic() - start, 1),
                "exit",
                result.returncode,
                flush=True,
            )
            if result.returncode:
                raise RuntimeError("Sample render failed: " + folder.name)
    asyncio.run(inspect(root, out / "stills", args.matrix, args.production))


if __name__ == "__main__":
    main()
