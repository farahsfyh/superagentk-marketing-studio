#!/usr/bin/env python3
"""Testimonial quotes reel, 16:9: Brand profile + 1-3 genuine quotes + 1-3 photos -> a calm quote video with music.

  python3 testimonial_reel.py stills job.json [t ...]
  python3 testimonial_reel.py render job.json

Structure (96 BPM, beat 0.625 s, every change on a beat):
  intro   brand kicker + "In their words" title over a soft brand ground            4 beats
  quote   photo fills one half (alternating left/right), big quote mark, the quote
          written in word by word, attribution, "1 / 3"; length scales with words   ~10-13 beats each
  end     logo, default call to action, contact line, one business claim            6 beats
Photos map to quotes in order; with fewer photos than quotes they repeat with a different crop.
"""
import json, math, os, subprocess, sys, tempfile
from pathlib import Path
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

W, H, FPS, S = 1920, 1080, 30, 2
BEAT = 0.625
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INTER = "/usr/share/fonts/opentype/inter/"

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)
def e_out(p, k=3): return 1 - (1 - p) ** k
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

# ---------------------------------------------------------------- brand profile -> fonts, colours, end card
FONT_MAP = {   # Brand profile "Font" choice -> (heading file, index, body file, index)
    "Clean sans":     (INTER + "Inter-Bold.otf", 0, INTER + "Inter-Medium.otf", 0),
    "Display bold":   (INTER + "Inter-ExtraBold.otf", 0, INTER + "Inter-SemiBold.otf", 0),
    "Modern sans":    (INTER + "Inter-SemiBold.otf", 0, INTER + "Inter-Regular.otf", 0),
    "Friendly sans":  ("/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf", 0, "/usr/share/fonts/truetype/google-fonts/Poppins-Medium.ttf", 0),
    "Editorial serif": (os.path.join(HERE, "fonts", "Cormorant-SemiBold.ttf"), 0, INTER + "Inter-Medium.otf", 0),
    "Classic serif":  ("/usr/share/fonts/truetype/crosextra/Caladea-Bold.ttf", 0, "/usr/share/fonts/truetype/crosextra/Caladea-Regular.ttf", 0),
    "Chinese sans":   ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2, "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
}
def load_font(spec, px):
    path, idx = spec
    if not os.path.exists(path): path, idx = os.path.abspath(os.path.join(HERE,"../../assets/fonts/Inter.ttf")), 0
    return ImageFont.truetype(path, int(px * S), index=idx)

class Reel:
    def __init__(self, path):
        self.base = os.path.dirname(os.path.abspath(path)); c = self.cfg = json.loads(Path(path).read_text(encoding="utf-8"))
        p = lambda f: f if os.path.isabs(f) else os.path.join(self.base, f)
        bp = c.get("brand_profile", {})
        if isinstance(bp, str): bp = json.loads(Path(p(bp)).read_text(encoding="utf-8"))
        self.bp = bp
        col = bp.get("colours") or bp.get("colors") or {}
        self.bg = hexrgb(col.get("background") or "#FBF7F3"); self.ink = hexrgb(col.get("text") or "#1C2038")
        acc = col.get("accent") or "#EC4899"; self.accent = hexrgb(acc)
        self.accent2 = hexrgb(col.get("accent_2") or "#F97316")
        self.muted = tuple(int(a * 0.55 + b * 0.45) for a, b in zip(self.ink, self.bg))
        fsel = bp.get("font") or "Clean sans"
        fm = FONT_MAP.get(fsel, FONT_MAP["Clean sans"]); head, body = (fm[0], fm[1]), (fm[2], fm[3])
        if c.get("font_path"):head=body=(c["font_path"],0)
        self.F = {"quote": load_font(head, 56), "title": load_font(head, 112), "body": load_font(body, 30),
                  "kick": load_font(body,24), "mark": ImageFont.truetype(os.path.join(HERE, "fonts", "Cormorant-SemiBold.ttf"), 360 * S),
                  "cta": load_font(head, 40), "by": load_font(body, 30)}
        self.logo = None
        if bp.get("logo"):
            lp = p(bp["logo"])
            if os.path.exists(lp): self.logo = Image.open(lp).convert("RGBA")
        self.quotes = [q for q in c["quotes"][:3] if q.get("text")]
        if not self.quotes: raise SystemExit("quote 1 is required")
        self.photos = [ImageOps.exif_transpose(Image.open(p(ph["file"]))).convert("RGB") for ph in c["photos"][:3]]
        self.pspec = c["photos"][:3]
        if not self.photos: raise SystemExit("need 1-3 photos")
        # timeline
        self.segs = [("intro", None, 4 * BEAT)]
        for i, q in enumerate(self.quotes):
            n = len(q["text"].split()); beats = max(10, math.ceil((1.2 + n * 0.07 + 1.0 + n * 0.26 + 1.6) / BEAT))
            self.segs.append(("quote", i, beats * BEAT))
        self.segs.append(("end", None, 6 * BEAT))
        if c.get("segments"):
            self.segs=[tuple(s) for s in c["segments"]]
        t = 0.0; self.starts = []
        for s in self.segs: self.starts.append(t); t += s[2]
        self.total = t
        self.ground = self.make_ground()

    def make_ground(self):
        a = np.ones((H, W, 3), np.float32) * np.array(self.bg, np.float32)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        for (cx, cy, r), c in (((0.1, 0.1, 0.55), self.accent), ((0.95, 0.95, 0.6), self.accent2)):
            d = np.sqrt(((xx - cx * W) / (r * W)) ** 2 + ((yy - cy * H) / (r * W)) ** 2)
            w = np.clip(1 - d, 0, 1) ** 2 * 0.10
            a = a * (1 - w[..., None]) + np.array(c, np.float32) * w[..., None]
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

    # ---------------- helpers
    def grad_text(self, ov, xy, text, f, alpha, cols=None):
        cols = cols or [self.accent, self.accent2]
        bb = f.getbbox(text); w, h = int(f.getlength(text)) + 8, bb[3] + 10
        m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).text((0, 0), text, font=f, fill=int(255 * alpha))
        g = np.linspace(0, 1, w)[None, :, None]; arr = np.array(cols[0], np.float32) * (1 - g) + np.array(cols[1], np.float32) * g
        gi = Image.fromarray(np.repeat(arr, h, 0).astype(np.uint8)).convert("RGBA"); gi.putalpha(m)
        ov.alpha_composite(gi, (int(xy[0]), int(xy[1])))

    def tracked(self, d, s, f, x, y, col, a, track=5, center=False):
        if a <= 0.004 or not s: return
        while sum(f.getlength(c) for c in s)+track*S*(len(s)-1)>1640*S and f.size>4*S:
            f=f.font_variant(size=f.size-2*S);track=max(0,track-.2)
        tw = sum(f.getlength(c) for c in s) + track * S * (len(s) - 1); xx = x * S - (tw / 2 if center else 0)
        for c in s: d.text((xx, y * S), c, font=f, fill=col + (int(255 * a),)); xx += f.getlength(c) + track * S

    def photo(self, i, w, h, z):
        k = i % len(self.photos); im = self.photos[k]; sp = self.pspec[k]
        if self.cfg.get("safe_fit"):
            photo=ImageOps.contain(im,(w,h),Image.Resampling.LANCZOS)
            card=Image.new("RGB",(w,h),self.bg);card.paste(photo,((w-photo.width)//2,(h-photo.height)//2));return card
        fx, fy = sp.get("focus") or (im.width / 2, im.height * 0.45)
        z *= sp.get("zoom", 1.0) * (1.12 if i >= len(self.photos) else 1.0)
        K = max(w / im.width, h / im.height) * z; cw, ch = w / K, h / K
        sx = clamp(fx - cw / 2, 0, im.width - cw); sy = clamp(fy - ch / 2, 0, im.height - ch)
        return im.transform((w, h), Image.EXTENT, (sx, sy, sx + cw, sy + ch), resample=Image.BICUBIC)

    def wrap(self, text, f, maxw):
        rows, cur = [], ""
        cjk=bool(re.search(r"[\u3400-\u9fff]",text)); joiner="" if cjk else " "
        for w_ in (list(text) if cjk else text.split()):
            trial = cur+w_ if cjk else (cur + joiner + w_).strip()
            if cur and f.getlength(trial) > maxw * S: rows.append(cur); cur = w_
            else: cur = trial
        if cur: rows.append(cur)
        return rows

    # ---------------- segments
    def intro(self, u):
        base = self.ground.copy(); ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        name = (self.bp.get("business_name") or "").upper()
        a = e_out(prog(u, 0.15, 0.6)); self.tracked(d, name, self.F["kick"], W / 2, 400 + (1 - a) * 20, self.accent, a, 6, True)
        title = self.cfg.get("title", "In their words"); f = self.F["title"]
        while f.getlength(title)>1640*S and f.size>4*S:f=f.font_variant(size=f.size-2*S)
        a = e_out(prog(u, 0.35, 0.9)); tw = f.getlength(title)
        if a > 0.004: d.text((W / 2 * S - tw / 2, (450 + (1 - a) * 30) * S), title, font=f, fill=self.ink + (int(255 * a),))
        lp = e_out(prog(u, 0.7, 1.4)); lw = 140 * lp
        if lw > 1: d.rounded_rectangle(((W / 2 - lw / 2) * S, 600 * S, (W / 2 + lw / 2) * S, 606 * S), radius=3 * S, fill=self.accent + (255,))
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S)); return base.convert("RGB")

    def quote(self, i, u, dur):
        base = self.ground.copy(); q = self.quotes[i]
        left = i % 2 == 0; pw = 1060
        px0 = 0 if left else W - pw
        img = self.photo(i, pw, H, 1.0 + 0.06 * clamp(u / (dur + 0.6)))
        base.paste(img, (px0, 0))
        ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        tx = (pw + 110) if left else 140; tw_ = W - pw - 250
        f = self.F["quote"]; rows = self.wrap(q["text"], f, tw_)
        while (len(rows) > 6 or any(f.getlength(row)>tw_*S for row in rows)) and f.size > 2*S:
            f = f.font_variant(size=int(f.size * 0.9)); rows = self.wrap(q["text"], f, tw_)
        lh = f.size / S * 1.32; block = 170 + lh * len(rows) + 90; top = (H - block) / 2
        # quote mark
        a = e_out(prog(u, 0.15, 0.55)); sc = 0.7 + 0.3 * e_out(prog(u, 0.15, 0.55))
        if a > 0.004:
            fm = self.F["mark"].font_variant(size=int(self.F["mark"].size * sc))
            self.grad_text(ov, (tx * S - 10 * S, (top - 90) * S), "“", fm, a)
        # words one by one
        t0 = 0.55; per = 0.07; wi = 0
        for r, row in enumerate(rows):
            xx = tx * S
            cjk=bool(re.search(r"[\u3400-\u9fff]",q["text"]))
            for w_ in (list(row) if cjk else row.split()):
                pa = e_out(prog(u, t0 + wi * per, t0 + wi * per + 0.35)); wi += 1
                if pa > 0.004: d.text((xx, (top + 170 + r * lh + (1 - pa) * 14) * S), w_, font=f, fill=self.ink + (int(255 * pa),))
                xx += f.getlength(w_ + ("" if cjk else " "))
        tb = t0 + wi * per + 0.2
        a = e_out(prog(u, tb, tb + 0.5)); y = top + 170 + lh * len(rows) + 36
        if a > 0.004:
            d.rounded_rectangle((tx * S, (y + 18) * S, (tx + 40) * S, (y + 22) * S), radius=2 * S, fill=self.accent + (int(255 * a),))
            by=q.get("by") or self.cfg.get("default_by","Customer"); fb=self.F["by"]
            while fb.getlength(by)>(tw_-56)*S and fb.size>4*S:fb=fb.font_variant(size=fb.size-2*S)
            d.text(((tx+56)*S,y*S),by,font=fb,fill=self.muted+(int(255*a),))
        if len(self.quotes) > 1:
            self.tracked(d, f"{i + 1} / {len(self.quotes)}", self.F["kick"], tx, H - 110, self.muted, e_out(prog(u, 0.3, 0.8)), 4)
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S)); return base.convert("RGB")

    def end(self, u):
        base = self.ground.copy(); ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        bp = self.bp; y = 330
        if self.logo is not None:
            a = e_out(prog(u, 0.1, 0.6)); hh = min(120,500*self.logo.height/self.logo.width); lw = int(self.logo.width * hh / self.logo.height);hh=int(hh)
            lg = self.logo.resize((lw * S, hh * S), Image.LANCZOS); lg.putalpha(lg.getchannel("A").point(lambda v: int(v * a)))
            ov.alpha_composite(lg, (int((W / 2 - lw / 2) * S), int((y + (1 - a) * 20) * S))); y += hh + 60
        elif bp.get("business_name"):
            f=self.F["title"]
            while f.getlength(bp["business_name"])>1640*S and f.size>4*S:f=f.font_variant(size=f.size-2*S)
            a=e_out(prog(u,0.1,0.6));tw=f.getlength(bp["business_name"])
            d.text((W / 2 * S - tw / 2, y * S), bp["business_name"], font=f, fill=self.ink + (int(255 * a),)); y += 140
        cta = bp.get("default_cta")
        if cta:
            f=self.F["cta"]
            while f.getlength(cta)>1640*S and f.size>4*S:f=f.font_variant(size=f.size-2*S)
            a=e_out(prog(u,0.4,0.9));tw=f.getlength(cta)
            if a > 0.004: d.text((W / 2 * S - tw / 2, (y + (1 - a) * 20) * S), cta, font=f, fill=self.ink + (int(255 * a),))
            y += 80
        c = bp.get("contact", {}) or {}
        parts = [c.get(k) for k in ("website", "whatsapp", "phone", "email") if c.get(k)]
        if parts:
            line=" · ".join(parts);f=self.F["body"]
            while f.getlength(line)>1640*S and f.size>4*S:f=f.font_variant(size=f.size-2*S)
            a=e_out(prog(u,0.6,1.1));tw=f.getlength(line)
            if a > 0.004: d.text((W / 2 * S - tw / 2, y * S), line, font=f, fill=self.muted + (int(255 * a),))
            y += 60
        claims = [x for x in (bp.get("claims") or []) if x][:1]
        if claims:
            a = e_out(prog(u, 0.8, 1.3)); f = self.F["kick"]; s = claims[0].upper()
            track=5
            while sum(f.getlength(ch) for ch in s)/S+track*(len(s)-1)+56>1640 and f.size>4*S:
                f=f.font_variant(size=f.size-2*S);track*=.9
            pw = sum(f.getlength(ch) for ch in s) / S + track * (len(s) - 1) + 56
            if a > 0.004:
                d.rounded_rectangle(((W / 2 - pw / 2) * S, (y + 10) * S, (W / 2 + pw / 2) * S, (y + 62) * S), radius=26 * S, outline=self.accent + (int(255 * a),), width=2 * S)
                self.tracked(d, s, f, W / 2, y + 23, self.accent, a, track, True)
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S)); return base.convert("RGB")

    def seg_frame(self, j, u):
        kind, i, dur = self.segs[j]
        if kind == "intro": return self.intro(u)
        if kind == "end": return self.end(u)
        return self.quote(i, u, dur)

    def frame(self, t):
        j = max(k for k, s in enumerate(self.starts) if s <= t + 1e-9); u = t - self.starts[j]
        cur = self.seg_frame(j, u); TR = 0.6
        if j > 0 and u < TR:
            prev = self.seg_frame(j - 1, u + self.segs[j - 1][2]); p = e_io(u / TR)
            kind, i, _ = self.segs[j]
            # the new segment slides in from the side its photo sits on; the old one moves away
            direction = -1 if (kind == "quote" and i % 2 == 1) else 1
            if kind == "end": direction = 1 if (len(self.quotes) - 1) % 2 == 0 else -1
            off = int(W * p) * direction
            out = Image.new("RGB", (W, H), self.bg); out.paste(prev, (-off, 0)); out.paste(cur, (W * direction - off, 0))
            return out
        return cur

# ---------------------------------------------------------------- music
def make_audio(r, out_wav):
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; T = r.total; N = int((T + 2.0) * SR); rng = np.random.default_rng(4); ta = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, k: sosfilt(butter(2, f, k, fs=SR, output="sos"), x)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig))
        if j <= i: return
        s_ = sig[:j - i] * g; L[i:j] += s_ * (1 - max(0, pan)); R[i:j] += s_ * (1 + min(0, pan))
    BAR = 4 * BEAT
    chords = [[48, 60, 64, 67, 71], [45, 57, 60, 64, 67], [41, 57, 60, 65, 69], [43, 55, 59, 62, 67]]   # Cmaj7 Am7 Fmaj7 G
    def piano(m, d=1.6):
        t_ = np.arange(int(d * SR)) / SR; f = mtof(m)
        s_ = np.sin(2*np.pi*f*t_) + 0.35*np.sin(4*np.pi*f*t_)*np.exp(-t_/0.4) + 0.12*np.sin(6*np.pi*f*t_)*np.exp(-t_/0.2)
        return s_ * np.exp(-t_ / 0.9) * np.minimum(1, t_ / 0.003)
    tt = np.arange(int(.35 * SR)) / SR; kick = np.sin(2*np.pi*np.cumsum(48 + 80*np.exp(-tt/.02))/SR) * np.exp(-tt/.18)
    def shaker(): th = np.arange(int(.09 * SR)) / SR; return filt(rng.standard_normal(len(th)), 5000, "high") * np.exp(-th/.03) * np.minimum(1, th/.012)
    tc = np.arange(int(.18 * SR)) / SR; snap = filt(rng.standard_normal(len(tc)), [1500, 5000], "band") * np.exp(-tc/.035)
    nb = int(T / BEAT) + 2; intro_b = 4
    for b in range(nb):
        t0 = b * BEAT; ch = chords[int(t0 // BAR) % 4]
        if t0 > T - 0.3: break
        if b % 4 == 0:
            for m in ch[1:]: add(piano(m + 12, 2.6), t0 + 0.012 * (m % 3), 0.05)
            add(piano(ch[0], 2.6), t0, 0.10)
        add(piano(ch[1 + (b * 3) % 4] + 24, 0.8), t0 + BEAT / 2, 0.035, (-0.3, 0.3)[b % 2])
        if b >= intro_b and t0 < T - 3 * BEAT:
            if b % 2 == 0: add(kick, t0, 0.30)
            else: add(snap, t0, 0.10, 0.05)
            for s8 in (0, 0.5): add(shaker(), t0 + s8 * BEAT, 0.05, 0.3)
    def swoosh(d=0.6):
        n_ = int(d * SR); x = rng.standard_normal(n_); out = np.zeros(n_)
        for i in range(0, n_, 1200):
            fc = 600 * (4000 / 600) ** (i / n_); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        return out * np.sin(np.pi * np.linspace(0, 1, n_)) ** 2 / max(1e-6, np.abs(out).max())
    for s in r.starts[1:]: add(swoosh(), s - 0.1, 0.09)
    th = np.arange(int(3 * SR)) / SR; te = r.starts[-1]
    for m in (72, 76, 79, 84): add(np.sin(2*np.pi*mtof(m)*th) * np.exp(-th/1.3) * np.minimum(1, th/.005), te + 0.1, 0.05)
    fade = np.clip((T + 0.1 - ta) / 1.4, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = out_wav + ".raw.wav"; sf.write(raw, mix[:int(T * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=4.0dB,aresample=192000,alimiter=limit=0.80:attack=2:release=80:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    os.remove(raw)

def render(path):
    r = Reel(path)
    out = r.cfg.get("output", "testimonials_16x9.mp4"); out = out if os.path.isabs(out) else os.path.join(r.base, out)
    tmp = tempfile.mkdtemp(); vid, wav = os.path.join(tmp, "v.mp4"), os.path.join(tmp, "a.wav")
    make_audio(r, wav)
    nf = int(round(r.total * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(nf):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 150 == 0: print(f"frame {i}/{nf}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("wrote", out, f"{r.total:.2f}s")

if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "stills":
        r = Reel(path); ts = [float(x) for x in sys.argv[3:]] or [s + d * 0.85 for s, (_, _, d) in zip(r.starts, r.segs)]
        ims = [r.frame(x).resize((480, 270)) for x in ts]
        sh = Image.new("RGB", (480 * 4, 270 * math.ceil(len(ims) / 4)), "white")
        for k, im in enumerate(ims): sh.paste(im, ((k % 4) * 480, (k // 4) * 270))
        p = os.path.join(r.base, "stills.png"); sh.save(p); print("wrote", p, f"total {r.total:.2f}s", [round(s, 2) for s in r.starts])
    elif cmd == "render": render(path)
