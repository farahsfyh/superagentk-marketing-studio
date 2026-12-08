#!/usr/bin/env python3
"""Render a Brand Video Studio template to MP4.
usage: rec.py <template_dir> <config.json> <out.mp4> [--still t1 t2 ...] [--silent]
Loads template.html with window.CFG = config, renders every frame with render(t), builds the
music bed from window.MUSIC (music.py), places window.SFX hits, mixes any CFG.audio sources (speech, ducked),
loudness -14 LUFS / -1.5 dBTP, and muxes."""
import sys, os, json, subprocess, asyncio, tempfile
from pathlib import Path
import numpy as np, soundfile as sf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import music as M
from playwright.async_api import async_playwright

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FPS = 30; SR = 48000
SIZES = {'9:16': (1080, 1920), '1:1': (1080, 1080), '4:5': (1080, 1350), '16:9': (1920, 1080)}
HERE = os.path.dirname(os.path.abspath(__file__))
WHOOSH = os.path.join(HERE, "whoosh.wav")

def sfx(kind):
    rng = np.random.default_rng(3); t = np.arange(int(.6 * SR)) / SR
    if kind == "pop": s = np.sin(2 * np.pi * (500 + 900 * np.exp(-t * 40)) * t) * np.exp(-t * 30) * .5
    elif kind == "ding": s = sum(np.sin(2 * np.pi * f * t) * a for f, a in ((1568, 1), (3136, .3), (4700, .12))) * np.exp(-t * 4) * .35
    elif kind == "tick": s = np.sin(2 * np.pi * 2200 * t) * np.exp(-t * 120) * .5
    elif kind == "buzz": s = np.sign(np.sin(2 * np.pi * 110 * t)) * np.exp(-t * 5) * .18
    elif kind == "boom":
        f = 48 + 60 * np.exp(-t * 18); s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5.5) * .7
    elif kind == "sparkle": s = sum(np.sin(2 * np.pi * f * t) * np.exp(-((t - d) * 30) ** 2) for f, d in ((2637, .02), (3136, .08), (3951, .14), (5274, .2))) * .25
    elif kind == "soft": s = M.lp(rng.normal(0, 1, len(t)), 2500) * np.sin(np.pi * t / .6) ** 2 * .12
    elif kind == "whoosh" and os.path.exists(WHOOSH): s, _ = sf.read(WHOOSH); s = s.mean(1) if s.ndim > 1 else s; s = s * .32
    else: s = M.bp(rng.normal(0, 1, len(t)), 600, 6000) * np.sin(np.pi * t / .6) ** 3 * .25
    return np.stack([s, s], 1)

def build_audio(cfg, music_spec, sfx_list, total, out_wav):
    mix_len = total + music_spec.get("tail", 2.5)
    n = int(mix_len * SR); out = np.zeros((n, 2))
    if cfg.get("music_file"):
        tmp = out_wav + ".music.wav"
        subprocess.run([FFMPEG,"-y","-v","error","-stream_loop","-1","-i",cfg["music_file"],"-t",str(mix_len),"-ar",str(SR),"-ac","2",tmp],check=True)
        bed,_=sf.read(tmp,always_2d=True);out[:min(n,len(bed))]+=bed[:n]
    elif cfg.get("music", True) is not False:
        m = M.render(music_spec); m = np.stack([np.interp(np.arange(int(len(m) * SR / M.SR)) * M.SR / SR, np.arange(len(m)), m[:, c]) for c in (0, 1)], 1)
        mg = cfg.get("music_gain", 1.0); out[:min(n, len(m))] += m[:n] * mg
    for s in sfx_list:
        x = sfx(s.get("type", "pop")) * s.get("g", 1.0); i = int(max(0, s["t"]) * SR); j = min(n, i + len(x)); out[i:j] += x[:j - i]
    speech = np.zeros((n, 2)); senv = np.zeros(n)
    for a in cfg.get("audio", []):
        tmp = tempfile.mktemp(suffix=".wav")
        subprocess.run([FFMPEG, "-y", "-v", "error", "-ss", str(a.get("ss", 0)), "-t", str(a["dur"]), "-i", a["file"], "-ac", "1", "-ar", str(SR), tmp], check=True)
        x, _ = sf.read(tmp); i = int(a["t0"] * SR); j = min(n, i + len(x)); g = a.get("gain", 1.0)
        fl = min(len(x), int(.03 * SR)); x[:fl] *= np.linspace(0, 1, fl); x[-fl:] *= np.linspace(1, 0, fl)
        speech[i:j] += np.stack([x[:j - i], x[:j - i]], 1) * g; senv[i:j] += np.abs(x[:j - i])
    if senv.any():   # music + sfx sit ~16 dB under the voice, ducked while someone speaks
        from scipy.ndimage import uniform_filter1d
        k = int(.3 * SR); e = uniform_filter1d(senv, k); e = np.clip(e / (np.percentile(e[e > 0], 60) + 1e-9), 0, 1)
        rms_s = np.sqrt((speech[senv > 0] ** 2).mean()); rms_m = np.sqrt((out ** 2).mean()) + 1e-9
        out *= (rms_s / rms_m) * 10 ** (-16 / 20) * (1 - .5 * e)[:, None]
        out += speech
    sf.write(out_wav + ".raw.wav", out, SR)
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", out_wav + ".raw.wav", "-af", "loudnorm=I=-14:TP=-2.5:LRA=11,alimiter=limit=0.74:level=false", "-ar", str(SR), out_wav], check=True)

def finalize_audio(out):
    import re
    def measure():
        result=subprocess.run([FFMPEG,"-hide_banner","-i",out,"-af","loudnorm=I=-14:TP=-2:LRA=11:print_format=json","-f","null","-"],capture_output=True,text=True,check=True)
        return json.loads(re.findall(r"\{[^{}]+\}",result.stderr,re.S)[-1])
    stats=measure()
    for attempt in range(3):
        loudness=float(stats['input_i']);peak=float(stats['input_tp'])
        if -15<=loudness<=-13 and peak<=-1.5:break
        safe=out+'.safe.mp4'
        filters=(f'volume={-14-loudness}dB,aresample=192000,alimiter=limit=0.65:attack=1:release=50:level=false,aresample=48000' if not -15<=loudness<=-13 else f'volume={-2-peak}dB')
        subprocess.run([FFMPEG,"-y","-v","error","-i",out,"-c:v","copy","-af",filters,"-c:a","aac","-b:a","192k","-movflags","+faststart",safe],check=True)
        os.replace(safe,out);stats=measure()
    Path(out+'.audio-qa.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
    if not (-15<=float(stats['input_i'])<=-13 and float(stats['input_tp'])<=-1.5):
        raise RuntimeError('Final audio does not meet the loudness/true-peak gate.')

async def main():
    tdir, cfgp, out = sys.argv[1], sys.argv[2], sys.argv[3]
    cfg = json.load(open(cfgp, encoding="utf-8")); W, H = SIZES[cfg.get("size", "9:16")]
    still = "--still" in sys.argv; silent = "--silent" in sys.argv
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--allow-file-access-from-files"])
        pg = await b.new_page(viewport={"width": W, "height": H})
        await pg.add_init_script(f"window.CFG = {json.dumps(cfg)};")
        await pg.goto(__import__("pathlib").Path(tdir, "template.html").resolve().as_uri())
        await pg.evaluate("ready()"); await pg.wait_for_timeout(400)
        total = await pg.evaluate("TOTAL"); mspec = await pg.evaluate("MUSIC"); sfx_list = await pg.evaluate("SFX")
        scenes = await pg.evaluate("SCENES")
        for hit in sfx_list:
            if hit.get('realTime'): continue
            owner=next((scene for scene in scenes if scene['sourceStart'] <= hit['t'] < scene['sourceEnd']),None)
            if owner:
                ratio=(owner['end']-owner['start'])/(owner['sourceEnd']-owner['sourceStart'])
                hit['t']=owner['start']+(hit['t']-owner['sourceStart'])*ratio
        if still:
            ts = [float(x) for x in sys.argv[sys.argv.index("--still") + 1:] if not x.startswith("--")]
            os.makedirs(out, exist_ok=True)
            for t in ts:
                await pg.evaluate(f"render({t})"); await pg.evaluate("STUDIO.settle()")
                await pg.screenshot(path=os.path.join(out, f"{t:06.2f}.jpg"), type="jpeg", quality=85)
            print("total", round(total, 2), "beats", mspec["beats"]); await b.close(); return
        prepared_audio = None
        if cfg.get('production') and cfg.get('template') == 'talking-head-remix' and not silent:
            from editor.transcription import word_transcript
            import difflib,re
            print('ALIGNING Final audio and word captions',flush=True)
            awav = out+'.a.wav';build_audio(cfg,mspec,sfx_list,total,awav)
            prepared_audio = out+'.final.m4a'
            subprocess.run([FFMPEG,'-y','-v','error','-i',awav,'-af','aresample=192000,alimiter=limit=0.65:attack=1:release=50:level=false,aresample=48000','-c:a','aac','-b:a','192k',prepared_audio],check=True)
            finalize_audio(prepared_audio)
            spoken=word_transcript(prepared_audio,cfg.get('lang','en'))
            expected=cfg['content']['words']
            token=lambda value:re.sub(r'[^\w]','',value.lower())
            matcher=difflib.SequenceMatcher(None,[token(w['w']) for w in expected],[token(w['w']) for w in spoken])
            for block in matcher.get_matching_blocks():
                for i in range(block.size):
                    original=expected[block.a+i];aligned=spoken[block.b+i]
                    original.update(t=aligned['t'],end=aligned['end'])
            Path(out+'.aligned.json').write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
            await pg.close();pg=await b.new_page(viewport={'width':W,'height':H})
            await pg.add_init_script(f"window.CFG = {json.dumps(cfg)};")
            await pg.goto(Path(tdir,'template.html').resolve().as_uri());await pg.evaluate('ready()')
        nfr = int(round(total * FPS)); vtmp = out + ".v.mp4"
        ff = subprocess.Popen([FFMPEG, "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                               "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", vtmp], stdin=subprocess.PIPE)
        for f in range(nfr):
            await pg.evaluate(f"render({f / FPS})"); await pg.evaluate("STUDIO.settle()")
            ff.stdin.write(await pg.screenshot(type="jpeg", quality=92))
            if f % 15 == 0: print("PROGRESS", f, nfr, flush=True)
        print("PROGRESS", nfr, nfr, flush=True)
        ff.stdin.close(); code = ff.wait(); await b.close()
        if code: raise RuntimeError("Video encoding failed.")
    tail = mspec.get("tail", 2.5)
    if silent:
        os.replace(vtmp, out); return
    awav = out + ".a.wav"
    if not prepared_audio:build_audio(cfg, mspec, sfx_list, total, awav)
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", vtmp, "-i", prepared_audio or awav, "-map", "0:v", "-map", "1:a",
                    "-vf", f"tpad=stop_mode=clone:stop_duration={tail},fade=t=out:st={total + tail - 0.7:.3f}:duration=0.7",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", *(["-c:a","copy"] if prepared_audio else ["-af", "aresample=192000,alimiter=limit=0.65:attack=1:release=50:level=false,aresample=48000", "-c:a", "aac", "-b:a", "192k"]), "-shortest", "-movflags", "+faststart", out], check=True)
    finalize_audio(out)
    for f in (vtmp, awav, awav + ".raw.wav"):
        try: os.remove(f)
        except OSError: pass
    print("done", out, round(total + tail, 2))

if __name__ == "__main__": asyncio.run(main())
