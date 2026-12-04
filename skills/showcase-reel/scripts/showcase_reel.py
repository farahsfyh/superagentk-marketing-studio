#!/usr/bin/env python3
"""Showcase tour, 16:9: Brand profile + 3-12 photos (one short line each) -> a carousel tour with music.

  python3 showcase_reel.py stills job.json [t ...]
  python3 showcase_reel.py render job.json

Every photo is shown once, as a card in a carousel that glides one step left per photo:
the current card is large, the next one waits on the right, the previous one slides away.
The current card pans slowly through its photo once (no zoom pulsing, no repeated crops).
Copy sits in a column on the left: step number + one line per photo + a progress bar.
Photo 1 is the title, the last photo is the call to action (Brand profile CTA + contact).
Default 5 s per photo (8 beats at 96 BPM); set "seconds_per_photo" (4-7).
"""
import json, math, os, subprocess, sys, tempfile
from pathlib import Path
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

W, H, FPS, S = 1920, 1080, 30, 2
BEAT = 0.625
MOVE = 0.75                              # carousel glide between photos
CARD_W, CARD_H = 640, 960
INTER = "/usr/share/fonts/opentype/inter/"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# carousel slots: relative index -> (centre x, scale, opacity)
SLOTS = {-1: (1000, 0.6, 0.0), 0: (1250, 1.0, 1.0), 1: (1705, 0.70, 0.55), 2: (2060, 0.62, 0.30), 3: (2360, 0.6, 0.0)}

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)
def e_out(p, k=3): return 1 - (1 - p) ** k
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

FONT_MAP = {   # Brand profile "Font" -> (heading file, index, body file, index)
    "Clean sans":     (INTER + "Inter-Bold.otf", 0, INTER + "Inter-Medium.otf", 0),
    "Display bold":   (INTER + "Inter-ExtraBold.otf", 0, INTER + "Inter-SemiBold.otf", 0),
    "Modern sans":    (INTER + "Inter-SemiBold.otf", 0, INTER + "Inter-Regular.otf", 0),
    "Friendly sans":  ("/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf", 0, "/usr/share/fonts/truetype/google-fonts/Poppins-Medium.ttf", 0),
    "Editorial serif": (os.path.join(HERE, "fonts", "Cormorant-SemiBold.ttf"), 0, INTER + "Inter-Medium.otf", 0),
    "Classic serif":  ("/usr/share/fonts/truetype/crosextra/Caladea-Bold.ttf", 0, "/usr/share/fonts/truetype/crosextra/Caladea-Regular.ttf", 0),
    "Chinese sans":   ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2, "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
}
def load_font(path, idx, px):
    if not os.path.exists(path): path, idx = os.path.abspath(os.path.join(HERE,"../../assets/fonts/Inter.ttf")), 0
    return ImageFont.truetype(path, int(px * S), index=idx)

def slot(rel):
    """interpolate carousel slot parameters for a fractional relative index."""
    rel = max(-1.0, min(3.0, rel)); a = math.floor(rel); b = min(3, a + 1); f = rel - a
    pa, pb = SLOTS[int(a)], SLOTS[int(b)]
    return tuple(pa[i] + (pb[i] - pa[i]) * f for i in range(3))

class Reel:
    def __init__(self, path):
        self.base = os.path.dirname(os.path.abspath(path)); c = self.cfg = json.loads(Path(path).read_text(encoding="utf-8"))
        p = lambda f: f if os.path.isabs(f) else os.path.join(self.base, f)
        bp = c.get("brand_profile", {}) or {}
        if isinstance(bp, str): bp = json.loads(Path(p(bp)).read_text(encoding="utf-8"))
        self.bp = bp
        self.items = c["photos"]
        if not 3 <= len(self.items) <= 12: raise SystemExit("showcase needs 3-12 photos")
        self.imgs = [ImageOps.exif_transpose(Image.open(p(it["file"]))).convert("RGB") for it in self.items]
        self.n = len(self.items); self.step = float(c.get("seconds_per_photo", 5.0)); self.total = self.n * self.step
        col = bp.get("colours") or bp.get("colors") or {}; th = c.get("theme", {})
        g = lambda key, d: hexrgb(col.get(key) or th.get(key) or d)
        self.bgc = g("background", "#0F1012"); self.text = g("text", "#F4F2EE"); self.accent = g("accent", "#D39A5C")
        self.muted = tuple(int(a * 0.55 + b * 0.45) for a, b in zip(self.text, self.bgc))
        fm = FONT_MAP.get(bp.get("font") or "Clean sans", FONT_MAP["Clean sans"])
        if c.get("font_path"): fm = (c["font_path"],0,c["font_path"],0)
        self.F = {"h": load_font(fm[0], fm[1], 70), "title": load_font(fm[0], fm[1], 92), "num": load_font(fm[2],fm[3],150),
                  "of": load_font(fm[2],fm[3],34), "kick": load_font(fm[2],fm[3],24),
                  "cta": load_font(fm[0], fm[1], 34), "contact": load_font(fm[2], fm[3], 28)}
        self.glow = [im.resize((96, int(96 * im.height / im.width))).filter(ImageFilter.GaussianBlur(6)) for im in self.imgs]
        self._mask = {}

    # ---------------- time -> carousel position
    def pos(self, t):
        k = min(self.n - 1, int(t // self.step)); u = t - k * self.step
        if k > 0 and u < MOVE: return k - 1 + e_io(u / MOVE)
        return float(k)

    def rmask(self, w, h):
        k = (w, h)
        if k not in self._mask:
            m = Image.new("L", (w * S, h * S), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=26 * S, fill=255)
            self._mask[k] = m.reduce(S)
        return self._mask[k]

    def card(self, j, t, w, h):
        """the photo for card j at size w x h; the current card pans once through its photo."""
        im = self.imgs[j]; it = self.items[j]
        if self.cfg.get("safe_fit"):
            photo=ImageOps.contain(im,(w,h),Image.Resampling.LANCZOS)
            card=Image.new("RGB",(w,h),self.bgc);card.paste(photo,((w-photo.width)//2,(h-photo.height)//2));return card
        K = max(w / im.width, h / im.height); cw, ch = w / K, h / K
        fx = (it.get("focus") or (im.width / 2, im.height / 2))[0]
        sx = clamp(fx - cw / 2, 0, im.width - cw)
        span = im.height - ch
        t0 = j * self.step - MOVE; p = e_io(prog(t, t0, (j + 1) * self.step + MOVE))
        start, end = (0.25, 0.75) if j % 2 == 0 else (0.75, 0.25)
        pan = it.get("pan")                         # optional [start, end] as fractions of the free height
        if pan: start, end = pan
        sy = span * (start + (end - start) * p)
        return im.transform((w, h), Image.EXTENT, (sx, sy, sx + cw, sy + ch), resample=Image.BICUBIC)

    def background(self, s):
        a = math.floor(s); f = s - a
        def glow(j):
            g = self.glow[j].resize((W, int(W * self.glow[j].height / self.glow[j].width)), Image.BILINEAR)
            g = g.crop((0, (g.height - H) // 2, W, (g.height - H) // 2 + H))
            return Image.blend(Image.new("RGB", (W, H), self.bgc), g, 0.22)
        ga = glow(int(a))
        if f > 0.001 and a + 1 < self.n: ga = Image.blend(ga, glow(int(a) + 1), f)
        arr = np.asarray(ga, np.float32)
        xs = np.linspace(0, 1, W, dtype=np.float32)[None, :, None]
        arr = arr * (0.55 + 0.45 * xs) + np.array(self.bgc, np.float32) * (0.45 - 0.45 * xs)   # darker behind the copy
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # ---------------- text
    def words(self, line):
        if self.cfg.get("plain_copy"):
            return [(word,False) for word in (list(line) if re.search(r"[\u3400-\u9fff]",line) else line.split())]
        out, on = [], False
        for part in line.split("*"):
            for w_ in part.split(): out.append((w_, on))
            on = not on
        return out

    def wrap(self, line, f, maxw):
        rows, cur, cw = [], [], 0
        for w_, em in self.words(line):
            if cur and cw + f.getlength(w_) > maxw * S: rows.append(cur); cur, cw = [], 0
            cur.append((w_, em)); cw += f.getlength(w_ + " ")
        if cur: rows.append(cur)
        return rows

    def copy_block(self, d, k, t):
        """step k's copy; enters as the glide lands, leaves during the next glide."""
        tin = k * self.step + (0.38 if k > 0 else 0.25); tout = (k + 1) * self.step if k < self.n - 1 else None
        if t < tin - 0.01 or (tout is not None and t > tout + 0.32): return
        first, last = k == 0, k == self.n - 1
        f = self.F["title"] if (first or last) else self.F["h"]
        tx, tw = 150, 720
        line=self.items[k]["text"]
        while f.size>2*S and (any(f.getlength(w)>tw*S for w,_ in self.words(line)) or len(self.wrap(line,f,tw))>4): f=f.font_variant(size=f.size-2*S)
        rows = self.wrap(line, f, tw); lh = f.size / S * 1.14
        has_num = not (first or last)
        block = (210 if has_num else 0) + lh * len(rows) + (60 if last else 0)
        top = (H - block) / 2 - 10
        q = e_io(prog(t, tout, tout + 0.3)) if tout is not None else 0
        def anim(delay):
            pa = e_out(prog(t, tin + delay, tin + delay + 0.45)); return pa * (1 - q), (1 - pa) * 46 - q * 50
        kick = (self.bp.get("business_name") or "").upper() if (first or last) else ""
        if kick:
            a, dy = anim(0); xx = tx * S
            if a > 0.004:
                fk=self.F["kick"]
                while fk.getlength(kick)>tw*S and fk.size>2*S: fk=fk.font_variant(size=fk.size-2*S)
                d.text((xx,(top-64+dy)*S),kick,font=fk,fill=self.accent+(int(255*a),))
        y = top
        if has_num:
            a, dy = anim(0)
            if a > 0.004:
                num = f"{k:02d}"; fn = self.F["num"]
                d.text((tx * S, (y - 30 + dy) * S), num, font=fn, fill=self.text + (int(255 * a),))
                d.text((tx * S + fn.getlength(num) + 16 * S, (y + 92 + dy) * S), f"/ {self.n - 2:02d}", font=self.F["of"], fill=self.muted + (int(255 * a),))
                lw = 120 * e_out(prog(t, tin + 0.15, tin + 0.6)) * (1 - q)
                if lw > 1: d.rounded_rectangle((tx * S, (y + 168) * S, (tx + lw) * S, (y + 172) * S), radius=2 * S, fill=self.accent + (int(255 * a),))
            y += 210
        for r, row in enumerate(rows):
            a, dy = anim(0.1 + 0.08 * r)
            if a <= 0.004: continue
            xx = tx * S
            for w_, em in row:
                d.text((xx, (y + r * lh + dy) * S), w_, font=f, fill=(self.accent if em else self.text) + (int(255 * a),)); xx += f.getlength(w_ + ("" if re.search(r"[\u3400-\u9fff]",line) else " "))
        y += lh * len(rows)
        if last:
            c = self.bp.get("contact", {}) or {}
            parts = [c.get(x) for x in ("website", "whatsapp", "phone") if c.get(x)]
            a, dy = anim(0.45)
            if parts and a > 0.004:
                fc=self.F["contact"]; contact=" · ".join(parts)
                while fc.getlength(contact)>tw*S and fc.size>2*S: fc=fc.font_variant(size=fc.size-2*S)
                d.text((tx*S,(y+40+dy)*S),contact,font=fc,fill=self.muted+(int(255*a),))
            self._cta_pos = (tx, y + (110 if parts else 40), e_out(prog(t, tin + 0.6, tin + 1.0)))

    def progress(self, d, t):
        k = min(self.n - 1, int(t // self.step))
        if k == 0: return
        steps = self.n - 2; seg, gap = 64, 10; px, py = 150, 965
        for i in range(steps):
            x0 = px + i * (seg + gap)
            d.rounded_rectangle((x0 * S, py * S, (x0 + seg) * S, (py + 4) * S), radius=2 * S, fill=(255, 255, 255, 45))
            if k == self.n - 1 or i + 1 < k: done = 1.0
            elif i + 1 == k: done = prog(t, k * self.step + MOVE * 0.5, (k + 1) * self.step)
            else: done = 0.0
            if done > 0: d.rounded_rectangle((x0 * S, py * S, (x0 + seg * done) * S, (py + 4) * S), radius=2 * S, fill=self.text + (220,))

    # ---------------- frame
    def frame(self, t):
        s = self.pos(t)
        intro = e_out(prog(t, 0.0, 0.9))                   # opening: cards fly in from the right
        base = self.background(s)
        js = [j for j in range(self.n) if -1 < j - s + (1 - intro) * 1.6 < 3]
        js.sort(key=lambda j: abs(j - s), reverse=True)     # far cards first, current card last
        for j in js:
            cx, sc, al = slot(j - s + (1 - intro) * 1.6)
            if al <= 0.01: continue
            w, h = int(CARD_W * sc), int(CARD_H * sc)
            img = self.card(j, t, w, h)
            if al < 1: img = Image.blend(Image.new("RGB", (w, h), self.bgc), img, al)
            x0, y0 = int(cx - w / 2), int(H / 2 - h / 2)
            sh = self.rmask(w, h).filter(ImageFilter.GaussianBlur(24)).point(lambda v: int(v * 0.5 * al))
            base.paste((0, 0, 0), (x0 + 8, y0 + 22), sh)
            base.paste(img, (x0, y0), self.rmask(w, h))
        ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        self._cta_pos = None
        k = min(self.n - 1, int(t // self.step))
        for kk in (k - 1, k):
            if kk >= 0: self.copy_block(d, kk, t)
        self.progress(d, t)
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S)); base = base.convert("RGB")
        cta = self.bp.get("default_cta")
        if cta and self._cta_pos and self._cta_pos[2] > 0.004: self.button(base, cta, *self._cta_pos)
        return base

    def button(self, base, text, x, y, a):
        f = self.F["cta"]
        while f.getlength(text)>624*S and f.size>2*S:f=f.font_variant(size=f.size-2*S)
        tw = f.getlength(text) / S; w, h = int(tw + 96), 80
        lay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        d.rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=h * S // 2, fill=self.accent + (int(255 * a),))
        bb = f.getbbox(text); d.text(((w * S - f.getlength(text)) / 2, (h * S - (bb[1] + bb[3])) / 2), text, font=f, fill=self.bgc + (int(255 * a),))
        lay = lay.reduce(S); base.paste(lay, (int(x), int(y)), lay)

# ---------------------------------------------------------------- music
def make_audio(r, out_wav):
    """96 BPM warm house groove; a soft whoosh on every glide; resolves on the last photo."""
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; T = r.total; N = int((T + 2.5) * SR); rng = np.random.default_rng(21); ta = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, k: sosfilt(butter(2, f, k, fs=SR, output="sos"), x)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig))
        if j <= i: return
        s_ = sig[:j - i] * g; L[i:j] += s_ * (1 - max(0, pan)); R[i:j] += s_ * (1 + min(0, pan))
    BAR = 4 * BEAT; S16 = BEAT / 4
    chords = [[38, 57, 60, 64, 65], [34, 53, 57, 62, 65], [41, 57, 60, 64, 67], [36, 55, 60, 64, 67]]   # Dm9 Bbmaj7 Fmaj7 Cadd9
    tt = np.arange(int(.35 * SR)) / SR; kick = np.sin(2*np.pi*np.cumsum(46 + 100*np.exp(-tt/.02))/SR) * np.exp(-tt/.17)
    tc = np.arange(int(.22 * SR)) / SR; clap = filt(rng.standard_normal(len(tc)), [1100, 5000], "band") * np.exp(-tc/.05)
    def hat(d): th = np.arange(int(.12 * SR)) / SR; return filt(rng.standard_normal(len(th)), 8500, "high") * np.exp(-th / d)
    def bass(m, d):
        t_ = np.arange(int(d * SR)) / SR; f = mtof(m)
        return filt(np.sin(2*np.pi*f*t_) + 0.3*np.sign(np.sin(2*np.pi*f*t_)), 650, "low") * np.minimum(1, t_/.004) * np.exp(-t_/0.25)
    def keys(m, d=1.2):
        t_ = np.arange(int(d * SR)) / SR; f = mtof(m)
        return np.sin(2*np.pi*f*t_ + 0.7*np.sin(2*np.pi*f*t_)*np.exp(-t_/0.3)) * np.exp(-t_/0.7) * np.minimum(1, t_/.004)
    def pluck(m):
        t_ = np.arange(int(.35 * SR)) / SR; f = mtof(m)
        return filt(sum(np.sin(2*np.pi*f*k*t_)/k for k in range(1, 5)) * np.exp(-t_/0.1), 3200, "low")
    nb = int(T / BEAT) + 1; brk = int(nb * 0.6) // 8 * 8
    for b in range(nb):
        t0 = b * BEAT; ch = chords[(b // 4) % 4]
        if t0 > T - 2 * BEAT: break
        intro = b < 4; br = brk <= b < brk + 8
        if b % 4 == 0:
            for m in ch[1:]: add(keys(m + 12, 2.4), t0, 0.04, (-0.2, 0.2)[m % 2])
        if not (intro or br):
            add(kick, t0, 0.45)
            if b % 2 == 1: add(clap, t0, 0.15, 0.05)
            add(hat(.05), t0 + BEAT / 2, 0.07, -0.2)
            for s16 in (1, 3): add(hat(.015), t0 + s16 * S16, 0.03, 0.25)
            add(bass(ch[0], BEAT * 0.45), t0 + BEAT / 2, 0.28)
        if not intro:
            for s16 in (0, 2, 3):
                add(pluck(ch[1 + ((b * 4 + s16) % 4)] + 24), t0 + s16 * S16, 0.025 if not br else 0.04, (-0.35, 0.35)[s16 % 2])
    def sweep(d, f0, f1, shape):
        n_ = int(d * SR); x = rng.standard_normal(n_); out = np.zeros(n_)
        for i in range(0, n_, 1200):
            fc = f0 * (f1 / f0) ** (i / n_); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        out *= shape(np.linspace(0, 1, n_)); return out / max(1e-6, np.abs(out).max())
    for k in range(1, r.n): add(sweep(MOVE + 0.1, 500, 3500, lambda p: np.sin(np.pi * p) ** 2), k * r.step - 0.05, 0.08, (-0.3, 0.3)[k % 2])
    add(sweep(8 * BEAT, 300, 6000, lambda p: p ** 2.4), brk * BEAT, 0.08)
    tf = (r.n - 1) * r.step; th2 = np.arange(int(4 * SR)) / SR
    add(np.sin(2*np.pi*np.cumsum(42 + 60*np.exp(-th2/.05))/SR) * np.exp(-th2/0.9), tf, 0.3)
    for m in (62, 65, 69, 74): add(keys(m, 3.5), T - 2 * BEAT, 0.05)
    fade = np.clip((T + 0.1 - ta) / 1.4, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = out_wav + ".raw.wav"; sf.write(raw, mix[:int(T * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=-0.7dB,aresample=192000,alimiter=limit=0.80:attack=2:release=60:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    os.remove(raw)

def render(path):
    r = Reel(path)
    out = r.cfg.get("output", "showcase_16x9.mp4"); out = out if os.path.isabs(out) else os.path.join(r.base, out)
    tmp = tempfile.mkdtemp(); vid, wav = os.path.join(tmp, "v.mp4"), os.path.join(tmp, "a.wav")
    make_audio(r, wav)
    nf = int(round(r.total * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(nf):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 150 == 0: print(f"frame {i}/{nf}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("wrote", out, f"{r.total:.1f}s")

if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "stills":
        r = Reel(path); ts = [float(x) for x in sys.argv[3:]] or [k * r.step + r.step * 0.6 for k in range(r.n)]
        ims = [r.frame(x).resize((480, 270)) for x in ts]
        sh = Image.new("RGB", (480 * 4, 270 * math.ceil(len(ims) / 4)), "white")
        for k, im in enumerate(ims): sh.paste(im, ((k % 4) * 480, (k // 4) * 270))
        p = os.path.join(r.base, "stills.png"); sh.save(p); print("wrote", p)
    elif cmd == "render": render(path)
