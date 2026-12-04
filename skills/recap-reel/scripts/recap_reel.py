#!/usr/bin/env python3
"""Recap / mix-and-match reel, 16:9: 2-10 photos or videos + context in, an edited recap with music out.

  python3 recap_reel.py plan   job.json            # print the scene list (auto plan if job has no "scenes")
  python3 recap_reel.py stills job.json [t ...]    # contact sheet of frames
  python3 recap_reel.py render job.json            # writes job["output"]

Scene types (each lasts N beats at 120 BPM, beat = 0.5 s; cuts are pushes that land on the beat):
  title      brand card + headline left, media panel right           default 6 beats
  quote      media panel left, testimonial right                     6
  statement  headline left, media panel right                        5
  duo        two media full-height side by side + caption pill       5
  trio       three media side by side + caption pill                 5
  full       one media full-frame (+ blurred fill if portrait) + pill 5
  list       headline + items popping in as pills (+ optional panel) 7
  stat       counting number + line, media panel right               7
  end        centred headline, sub, logo, url (+ optional CTA)       7
"""
import json, math, os, re, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

W, H, FPS, S = 1920, 1080, 30, 2
BEAT = 0.5
PUSH = 0.42
FD = "/usr/share/fonts/opentype/inter/"
DEFAULT_BEATS = dict(title=6, quote=6, statement=5, duo=5, trio=5, full=5, list=7, stat=7, end=7)
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp")

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)
def e_out(p, k=3): return 1 - (1 - p) ** k
def e_in(p): return p ** 3
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def back_out(p, s=1.6): p -= 1; return 1 + p * p * ((s + 1) * p + s)
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
def font(w, px, path=None):
    bundled = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../assets/fonts/Inter.ttf"))
    result = ImageFont.truetype(path or (FD + f"Inter-{w}.otf" if os.path.isfile(FD + f"Inter-{w}.otf") else bundled), int(px * S))
    try:
        result.set_variation_by_axes([{"SemiBold":600,"Bold":700,"ExtraBold":800}.get(w,500) if b"Weight" in axis["name"] else axis["default"] for axis in result.get_variation_axes()])
    except (OSError, AttributeError):
        pass
    return result

THEME_DEFAULT = dict(bg=["#F7FAFF", "#EAF2FC"], glows=["#50E6FF", "#0F6CBD", "#786EFF"], ink="#0B1F3A",
                     hero=["#0F6CBD", "#2A9DF4", "#3FC7E8"], sub="#4A5B75", pill="#2B4F6E", accent="#0F6CBD")

# ---------------------------------------------------------------- media
class Media:
    def __init__(self, spec, base):
        self.spec = spec = spec if isinstance(spec, dict) else {"file": spec}
        self.path = spec["file"] if os.path.isabs(spec["file"]) else os.path.join(base, spec["file"])
        self.is_photo = self.path.lower().endswith(IMG_EXT)
        if self.is_photo:
            self.img = ImageOps.exif_transpose(Image.open(self.path)).convert("RGB"); self.w, self.h = self.img.size; self.dur = None
        else:
            pr = json.loads(subprocess.run([os.getenv("FFPROBE", "ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                                            "stream=width,height:stream_tags=rotate:stream_side_data=rotation:format=duration",
                                            "-of", "json", self.path], capture_output=True, text=True).stdout)
            st = pr["streams"][0]; self.w, self.h = st["width"], st["height"]
            rot = abs(int(float((st.get("tags") or {}).get("rotate", 0) or 0)))
            for sd in st.get("side_data_list", []) or []:
                if "rotation" in sd: rot = abs(int(float(sd["rotation"])))
            if rot in (90, 270): self.w, self.h = self.h, self.w
            self.dur = float(pr["format"]["duration"])
        self.focus = tuple(spec.get("focus") or (self.w / 2, self.h * 0.45))
        self.trim = spec.get("trim") or [0, self.dur]
        self.portrait = self.h > self.w * 1.05

class Clip:
    """One use of a media item inside one rect, for one scene."""
    def __init__(self, media, rw, rh, dur, kb_dir=1):
        self.m, self.rw, self.rh, self.dur, self.kb = media, int(rw), int(rh), dur, kb_dir
        self.proc = None; self.idx = -1; self.last = None
    def _cover_box(self, z):
        m = self.m; K = max(self.rw / m.w, self.rh / m.h) * z
        cw, ch = self.rw / K, self.rh / K
        fx, fy = m.focus
        x0 = clamp(fx - cw / 2, 0, m.w - cw); y0 = clamp(fy - ch / 2, 0, m.h - ch)
        return x0, y0, cw, ch
    def frame(self, u):
        m = self.m
        if m.is_photo:
            p = clamp(u / max(self.dur, 0.1))
            if m.spec.get("safe_fit"):
                photo = ImageOps.contain(m.img, (max(1, int(self.rw * (.92 + .04 * p))), max(1, int(self.rh * (.92 + .04 * p)))), Image.Resampling.LANCZOS)
                result = Image.new("RGB", (self.rw, self.rh), m.spec.get("background", "#f6f1e8"))
                result.paste(photo, ((self.rw - photo.width)//2, (self.rh - photo.height)//2))
                return result
            z = 1.0 + 0.07 * (p if self.kb > 0 else 1 - p)
            x0, y0, cw, ch = self._cover_box(z)
            # gentle drift toward the focus
            return m.img.transform((self.rw, self.rh), Image.EXTENT, (x0, y0, x0 + cw, y0 + ch), resample=Image.BICUBIC)
        if self.proc is None:
            t0, t1 = m.trim[0], (m.trim[1] if m.trim[1] else m.dur)
            avail = max(0.2, t1 - t0); need = self.dur + PUSH + 0.1
            slow = clamp(need / avail, 1.0, 1.6)
            x0, y0, cw, ch = self._cover_box(1.0)
            vf = (f"setpts={slow:.4f}*PTS,fps={FPS},crop={int(cw)}:{int(ch)}:{int(x0)}:{int(y0)},"
                  f"scale={self.rw}:{self.rh}:flags=lanczos,format=rgb24")
            if m.spec.get("safe_fit"):
                colour = m.spec.get("background", "#f6f1e8").replace('#','0x')
                vf = (f"setpts={slow:.4f}*PTS,fps={FPS},scale={self.rw-60}:{self.rh-60}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                      f"pad={self.rw}:{self.rh}:(ow-iw)/2:(oh-ih)/2:color={colour},setsar=1,format=rgb24")
            self.proc = subprocess.Popen([os.getenv("FFMPEG", "ffmpeg"), "-loglevel", "error", "-ss", f"{t0:.3f}", "-t", f"{avail:.3f}", "-i", m.path,
                                          "-an", "-vf", vf, "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
        want = int(u * FPS); fs = self.rw * self.rh * 3
        while self.idx < want:
            buf = self.proc.stdout.read(fs)
            if len(buf) < fs: break
            self.last = Image.frombytes("RGB", (self.rw, self.rh), buf); self.idx += 1
        if self.last is None: raise ValueError('The recap clip could not be decoded.')
        return self.last
    def close(self):
        if self.proc:
            self.proc.kill()
            self.proc.communicate()
            self.proc = None

# ---------------------------------------------------------------- drawing helpers
_mask_cache = {}
def rounded_mask(w, h, r):
    k = (int(w), int(h), int(r))
    if k not in _mask_cache:
        m = Image.new("L", (int(w) * S, int(h) * S), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, int(w) * S - 1, int(h) * S - 1), radius=r * S, fill=255)
        _mask_cache[k] = m.reduce(S)
    return _mask_cache[k]

_shadow_cache = {}
def shadow(w, h, r, blur=34, alpha=60):
    k = (int(w), int(h), r)
    if k not in _shadow_cache:
        pad = blur * 3; m = Image.new("L", (int(w) + 2 * pad, int(h) + 2 * pad), 0)
        ImageDraw.Draw(m).rounded_rectangle((pad, pad + 14, pad + int(w), pad + int(h) + 14), radius=r, fill=alpha)
        _shadow_cache[k] = (m.filter(ImageFilter.GaussianBlur(blur)), pad)
    return _shadow_cache[k]

def gradient_h(w, h, cols):
    cols = [np.array(c, np.float32) for c in cols]; xs = np.linspace(0, 1, max(2, int(w)))
    seg = (len(cols) - 1) * xs; i = np.minimum(seg.astype(int), len(cols) - 2); f = (seg - i)[:, None]
    row = np.array([cols[a] for a in i]) * (1 - f) + np.array([cols[a + 1] for a in i]) * f
    return Image.fromarray(np.repeat(row[None], int(h), 0).astype(np.uint8))

# ---------------------------------------------------------------- reel
class Reel:
    def __init__(self, cfg_path):
        self.base = os.path.dirname(os.path.abspath(cfg_path))
        with open(cfg_path, encoding="utf-8") as source:
            c = self.cfg = json.load(source)
        th = dict(THEME_DEFAULT, **c.get("theme", {}))
        self.bg = [hexrgb(x) for x in th["bg"]]; self.glows = [hexrgb(x) for x in th["glows"]]
        self.ink = hexrgb(th["ink"]); self.hero = [hexrgb(x) for x in th["hero"]]; self.subc = hexrgb(th["sub"])
        self.pillc = hexrgb(th["pill"]); self.accent = hexrgb(th["accent"])
        self.media = [Media(m, self.base) for m in c["media"]]
        if not 2 <= len(self.media) <= 10: raise SystemExit("recap needs 2-10 media items")
        b = c.get("brand", {})
        lp = b.get("logo"); self.logo = None
        if lp:
            lp = lp if os.path.isabs(lp) else os.path.join(self.base, lp)
            self.logo = Image.open(lp).convert("RGBA")
        self.brand = b
        self.scenes = c.get("scenes") or auto_plan(c, self.media)
        t = 0.0
        for sc in self.scenes:
            sc["start"] = t; sc["dur"] = sc.get("beats", DEFAULT_BEATS[sc["type"]]) * BEAT; t += sc["dur"]
        self.total = t
        self.F = {"kick": font("SemiBold", 26), "h1": font("ExtraBold", 104), "h2": font("ExtraBold", 84), "h3": font("ExtraBold", 66),
                  "sub": font("SemiBold", 34), "quote": font("Bold", 60), "by": font("SemiBold", 30), "pill": font("Bold", 44),
                  "item": font("Bold", 46), "num": font("ExtraBold", 190), "url": font("SemiBold", 30), "cta": font("Bold", 34)}
        if c.get("font_path"):
            self.F = {name: font("Bold", f.size / S, c["font_path"]) for name, f in self.F.items()}
        self.card = self.make_card()
        self.clips = {}

    def close(self):
        for clip in self.clips.values(): clip.close()
        self.clips.clear()

    # ---------------- backgrounds
    def make_card(self):
        a = np.asarray(gradient_h(W, H, self.bg), np.float32)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        spots = [(0.12, 0.15, 0.55), (0.92, 0.85, 0.6), (0.75, 0.05, 0.45)]
        for (sx, sy, r), g in zip(spots, self.glows):
            d = np.sqrt(((xx - sx * W) / (r * W)) ** 2 + ((yy - sy * H) / (r * W)) ** 2)
            w = np.clip(1 - d, 0, 1) ** 2 * 0.22
            a = a * (1 - w[..., None]) + np.array(g, np.float32) * w[..., None]
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

    def clip(self, sc_i, slot, mi, rw, rh):
        k = (sc_i, slot)
        if k not in self.clips:
            sc = self.scenes[sc_i]
            self.clips[k] = Clip(self.media[mi], rw, rh, sc["dur"] + PUSH, kb_dir=1 if (sc_i + slot) % 2 == 0 else -1)
        return self.clips[k]

    # ---------------- text
    def segs(self, line, f, em):
        out, on = [], False
        for part in line.split("*"):
            if part: out.append((part, on))
            on = not on
        return out

    def wrap(self, text, f, maxw):
        lines = []
        for para in text.split("\n"):
            words, cur = (list(para) if re.search(r'[\u3400-\u9fff]', para) and ' ' not in para else para.split(" ")), ""
            joiner = '' if words == list(para) else ' '
            for wd in words:
                trial = (cur + joiner + wd).strip()
                if cur and f.getlength(trial.replace("*", "")) > maxw * S: lines.append(cur); cur = wd
                else: cur = trial
            lines.append(cur)
        # keep *emphasis* balanced per line
        out, open_ = [], False
        for ln in lines:
            s = ("*" if open_ else "") + ln
            if ln.count("*") % 2: open_ = not open_
            if open_: s += "*"
            out.append(s)
        return out

    def draw_rich(self, ov, x, y, line, f, alpha, align="left", cx=None):
        """draw one line; *emphasis* parts use the hero gradient."""
        d = ImageDraw.Draw(ov)
        parts = self.segs(line, f, True); tw = sum(f.getlength(p) for p, _ in parts)
        xx = (cx * S - tw / 2) if align == "center" else x * S
        for p, em in parts:
            if not em:
                d.text((xx, y * S), p, font=f, fill=self.ink + (int(255 * alpha),))
            else:
                bb = f.getbbox(p); pw, ph = int(f.getlength(p)) + 4, bb[3] + 8
                m = Image.new("L", (pw, ph), 0); ImageDraw.Draw(m).text((0, 0), p, font=f, fill=int(255 * alpha))
                g = gradient_h(pw, ph, self.hero).convert("RGBA"); g.putalpha(m)
                ov.alpha_composite(g, (int(xx), int(y * S)))
            xx += f.getlength(p)
        return tw / S

    def text_block(self, ov, u, x, yc, maxw, kicker, headline, sub, fkey="auto", align="left", t0=0.22):
        lines_raw = headline.split("\n")
        if fkey == "auto":
            n = sum(1 for _ in self.wrap(headline, self.F["h1"], maxw))
            fkey = "h1" if n <= 3 else ("h2" if n <= 4 else "h3")
        f = self.F[fkey]; lines = self.wrap(headline, f, maxw)
        while len(lines) > 3 and f.size > 36 * S:
            f = f.font_variant(size=f.size - 2*S)
            lines = self.wrap(headline, f, maxw)
        lh = f.size / S * 1.08; kh = 54 if kicker else 0
        sublines = self.wrap(sub, self.F["sub"], maxw) if sub else []
        sh = (30 + len(sublines) * 46) if sub else 0
        top = yc - (kh + lh * len(lines) + sh) / 2
        cx = x + maxw / 2
        def anim(k):
            p = e_out(prog(u, t0 + 0.07 * k, t0 + 0.07 * k + 0.45)); return p, (1 - p) * 30
        if kicker:
            a, dy = anim(0); self.tracked(ov, kicker.upper(), self.F["kick"], x, top + dy, self.accent, a, 4, align, cx)
        for i, ln in enumerate(lines):
            a, dy = anim(i + 1)
            if a > 0.004: self.draw_rich(ov, x, top + kh + i * lh + dy, ln, f, a, align, cx)
        for j, sl in enumerate(sublines):
            a, dy = anim(len(lines) + 1 + j)
            if a > 0.004:
                d = ImageDraw.Draw(ov); fs = self.F["sub"]; tw = fs.getlength(sl)
                xx = (cx * S - tw / 2) if align == "center" else x * S
                d.text((xx, (top + kh + lh * len(lines) + 30 + j * 46 + dy) * S), sl, font=fs, fill=self.subc + (int(255 * a),))
        return top + kh + lh * len(lines) + sh

    def tracked(self, ov, s, f, x, y, col, a, track, align="left", cx=None):
        if a <= 0.004: return
        d = ImageDraw.Draw(ov); tw = sum(f.getlength(c) for c in s) + track * S * (len(s) - 1)
        xx = (cx * S - tw / 2) if align == "center" else x * S
        for c in s:
            d.text((xx, y * S), c, font=f, fill=col + (int(255 * a),)); xx += f.getlength(c) + track * S

    # ---------------- panels & pills
    def panel(self, base, img, rect, u, delay=0.0, r=34, card=True):
        x0, y0, x1, y1 = [int(v) for v in rect]; w, h = x1 - x0, y1 - y0
        p = e_out(prog(u, delay, delay + 0.5))
        dx = int((1 - p) * 70)
        if card:
            sh, pad = shadow(w, h, r)
            base.paste((0, 0, 0), (x0 - pad + dx, y0 - pad), sh.point(lambda v: int(v * p)))
        m = rounded_mask(w, h, r) if r else Image.new("L", (w, h), 255)
        if p < 1: m = m.point(lambda v: int(v * p))
        base.paste(img, (x0 + dx, y0), m)

    def pill(self, base, text, cx, cy, a, f=None, scale=1.0):
        """frosted caption pill over footage."""
        if a <= 0.004: return
        f = f or self.F["pill"]; lines = text.split("\n")
        tw = max(f.getlength(l) for l in lines) / S; lh = f.size / S * 1.25
        w = int((tw + 64) * scale); h = int((lh * len(lines) + 34) * scale)
        x0, y0 = int(cx - w / 2), int(cy - h / 2)
        x0 = max(0, min(W - w, x0)); y0 = max(0, min(H - h, y0))
        region = base.crop((x0, y0, x0 + w, y0 + h)).filter(ImageFilter.GaussianBlur(16))
        tint = Image.new("RGB", (w, h), self.pillc)
        glass = Image.blend(region, tint, 0.58)
        m = rounded_mask(w, h, min(h / 2, 30)).point(lambda v: int(v * a))
        base.paste(glass, (x0, y0), m)
        lay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        d.rounded_rectangle((1, 1, w * S - 2, h * S - 2), radius=min(h / 2, 30) * S, outline=(255, 255, 255, int(70 * a)), width=2 * S)
        if scale > 0.98:
            for i, ln in enumerate(lines):
                lw = f.getlength(ln)
                d.text(((w * S - lw) / 2, (17 + i * lh) * S + (lh * S - f.size) / 2 - f.getbbox(ln)[1] * 0.15), ln, font=f, fill=(255, 255, 255, int(255 * a)))
        lay = lay.reduce(S); base.paste(lay, (x0, y0), lay)

    # ---------------- scenes
    def scene(self, i, u):
        sc = self.scenes[i]; ty = sc["type"]; dur = sc["dur"]
        base = self.card.copy(); ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        md = sc.get("media", [])
        def mclip(slot, rect):
            x0, y0, x1, y1 = rect; return self.clip(i, slot, md[slot], x1 - x0, y1 - y0).frame(u)
        post = []                                    # pills drawn after the overlay text
        if ty == "title":
            R = (1010, 70, 1830, 1010)
            if md: self.panel(base, mclip(0, R), R, u, 0.05)
            bot = self.text_block(ov, u, 130, 500, 800, sc.get("kicker", ""), sc["headline"], sc.get("sub"))
            if self.logo is not None: post.append(("logo", (130, min(960, bot + 70)), 54, e_out(prog(u, 0.7, 1.1))))
        elif ty == "quote":
            qx, qw = (220, 1480) if not md else (1010, 780)
            R = (90, 70, 910, 1010)
            if md: self.panel(base, mclip(0, R), R, u, 0.05)
            d = ImageDraw.Draw(ov); qf = font("ExtraBold", 240, self.cfg.get("font_path"))
            a0 = e_out(prog(u, 0.2, 0.6))
            mq = Image.new("L", (int(qf.getlength("“")) + 10, int(qf.size * 1.1)), 0); ImageDraw.Draw(mq).text((0, 0), "“", font=qf, fill=int(255 * a0))
            gq = gradient_h(mq.width, mq.height, self.hero).convert("RGBA"); gq.putalpha(mq); ov.alpha_composite(gq, (qx * S, 150 * S))
            lines = self.wrap(sc["quote"], self.F["quote"], qw); lh = 80
            top = 560 - (lh * len(lines) + 70) / 2
            for k, ln in enumerate(lines):
                p = e_out(prog(u, 0.35 + 0.06 * k, 0.8 + 0.06 * k))
                if p > 0.004: d.text((qx * S, (top + k * lh + (1 - p) * 26) * S), ln, font=self.F["quote"], fill=self.ink + (int(255 * p),))
            p = e_out(prog(u, 0.9, 1.3))
            if sc.get("by") and p > 0.004:
                d.text((qx * S, (top + len(lines) * lh + 30) * S), "— " + sc["by"], font=self.F["by"], fill=self.subc + (int(255 * p),))
        elif ty == "statement":
            R = (1010, 70, 1830, 1010)
            if md: self.panel(base, mclip(0, R), R, u, 0.05)
            self.text_block(ov, u, 130, 540, 800, sc.get("kicker", ""), sc["headline"], sc.get("sub"))
        elif ty in ("duo", "trio"):
            n = 2 if ty == "duo" else 3; g = 8; pw = (W - g * (n - 1)) / n
            base = Image.new("RGB", (W, H), (255, 255, 255))
            for k in range(n):
                R = (int(k * (pw + g)), 0, int(k * (pw + g) + pw), H-260 if self.cfg.get('safe_media') else H)
                base.paste(mclip(k, R), (R[0], R[1]))
            if sc.get("caption"): post.append(("pill", sc["caption"], 0.45))
        elif ty == "full":
            m0 = self.media[md[0]]
            if self.cfg.get('safe_media'):
                R = (90, 40, W-90, H-260)
                self.panel(base, mclip(0,R), R,u,card=False)
            elif m0.portrait:
                bg = self.clip(i, 9, md[0], W // 4, H // 4).frame(u).resize((W, H), Image.BILINEAR).filter(ImageFilter.GaussianBlur(30))
                base = Image.blend(bg, Image.new("RGB", (W, H), (20, 26, 36)), 0.35)
                ph = H - 80; pw = int(ph * m0.w / m0.h); R = ((W - pw) // 2, 40, (W + pw) // 2, 40 + ph)
                self.panel(base, mclip(0, R), R, u, 0.0, r=24, card=False)
            else:
                base = mclip(0, (0, 0, W, H))
            if sc.get("caption"): post.append(("pill", sc["caption"], 0.45))
        elif ty == "list":
            items = sc.get("items", [])
            if md:
                R = (1010, 70, 1830, 1010); self.panel(base, mclip(0, R), R, u, 0.05)
                tx, tw_, al = 130, 800, "left"
            else:
                tx, tw_, al = 260, 1400, "center"
            nrows = (len(items) + 1) // 2 if (len(items) >= 4 and not md) else len(items)
            bot = self.text_block(ov, u, tx, 540 - nrows * 52 - 20 if items else 540, tw_, sc.get("kicker", ""), sc["headline"], None, "h1" if not md else "h2", al)
            post.append(("items", items, bot + 56, tx, tw_, al))
        elif ty == "stat":
            R = (980, 120, 1830, 960)
            if md: self.panel(base, mclip(0, R), R, u, 0.05)
            num = str(sc["number"]); mt = re.match(r"([^\d]*)([\d,\.]+)(.*)", num)
            pre, val, suf = (mt.group(1), mt.group(2), mt.group(3)) if mt else ("", num, "")
            v = float(val.replace(",", "")); p = e_out(prog(u, 0.25, 1.6), 3)
            dec = len(val.split(".")[1]) if "." in val else 0
            cur = v * p; s = f"{cur:,.{dec}f}" if "," in val else f"{cur:.{dec}f}"
            line = num if p > 0.985 else pre + s
            f = self.F["num"]
            if f.getlength(num) > 760*S:
                f = f.font_variant(size=max(1,int(f.size*760*S/f.getlength(num))))
            a = e_out(prog(u, 0.15, 0.45))
            if sc.get("kicker"): self.tracked(ov, sc["kicker"].upper(), self.F["kick"], 130, 300, self.accent, a, 4)
            self.draw_rich(ov, 130, 340, "*" + line + "*", f, a)
            lines = self.wrap(sc.get("line", ""), self.F["h3"], 760)
            for k, ln in enumerate(lines):
                pp = e_out(prog(u, 0.5 + 0.08 * k, 0.95 + 0.08 * k))
                if pp > 0.004: self.draw_rich(ov, 130, 580 + k * 76 + (1 - pp) * 26, ln, self.F["h3"], pp)
        elif ty == "end":
            bot = self.text_block(ov, u, 260, 430, 1400, sc.get("kicker", ""), sc["headline"], sc.get("sub"), "h1", "center", 0.15)
            y = bot + 60
            if self.logo is not None: post.append(("logo_c", y, 96, e_out(prog(u, 0.55, 0.95)))); y += 96 + 28
            if self.brand.get("url"): post.append(("url", y, e_out(prog(u, 0.7, 1.1))))
            if sc.get("cta"): post.append(("cta", sc["cta"], y + 70, e_out(prog(u, 0.85, 1.25))))
        # compose
        ovr = ov.reduce(S); base = base.convert("RGBA"); base.alpha_composite(ovr); base = base.convert("RGB")
        for item in post:
            k = item[0]
            if k == "pill":
                a = prog(u, item[2], item[2] + 0.25); sc_ = 0.9 + 0.1 * back_out(clamp(a))
                self.pill(base, item[1], W / 2, 900, e_out(a), scale=1.0 if a >= 1 else sc_ if a > 0.6 else 0.97)
            elif k == "items":
                _, items, top, tx, tw_, al = item
                f = self.F["item"]; pw_ = max(f.getlength(it) for it in items) / S + 100 if items else 0
                if self.cfg.get('safe_media'): pw_ = min(650,pw_)
                cols = 2 if len(items) >= 4 and al == "center" else 1
                gx = 36
                for j, it in enumerate(items):
                    tin = 0.9 + j * BEAT
                    a = e_out(prog(u, tin, tin + 0.25))
                    if a <= 0.004: continue
                    if cols == 2:
                        r_, c_ = divmod(j, 2); cx = tx + tw_ / 2 + (c_ - 0.5) * (pw_ + gx)
                        self.item_pill(base, it, cx - pw_ / 2, top + r_ * 104, a, "left", cx, fixed=pw_)
                    else:
                        self.item_pill(base, it, tx, top + j * 100, a, al, tx + tw_ / 2)
            elif k in ("logo", "logo_c"):
                if self.logo is None or item[-1] <= 0.004: continue
                hh = min(item[2], max(1,int((800 if k=='logo' else 1400)*self.logo.height/self.logo.width))); lw = int(self.logo.width * hh / self.logo.height)
                lg = self.logo.resize((lw, hh), Image.LANCZOS)
                lg.putalpha(lg.getchannel("A").point(lambda v, a=item[-1]: int(v * a)))
                pos = item[1] if k == "logo" else (int(W / 2 - lw / 2), int(item[1]))
                base.paste(lg, (int(pos[0]), int(pos[1])), lg)
            elif k == "url":
                d = ImageDraw.Draw(base); f = self.F["url"]
                s = self.brand["url"]; tw = f.getlength(s) / S
                lay = Image.new("RGBA", (W * S, 120), (0, 0, 0, 0)); ImageDraw.Draw(lay).text(((W * S - f.getlength(s)) / 2, 0), s, font=f, fill=self.subc + (int(255 * item[2]),))
                lay = lay.reduce(S); base.paste(lay, (0, int(item[1])), lay)
            elif k == "cta":
                self.cta(base, item[1], W / 2, item[2], item[3])
        return base

    def item_pill(self, base, text, x, y, a, align, cx, fixed=None):
        f = self.F["item"]; tw = f.getlength(text) / S; w, h = int(fixed or (tw + 100)), 84
        if tw > w-100:
            f = f.font_variant(size=max(1,int(f.size*(w-100)/tw)))
        x0 = int(cx - w / 2) if align == "center" else int(x); y0 = int(y + (1 - a) * 20)
        sh, pad = shadow(w, h, 36, blur=16, alpha=40)
        base.paste((0, 0, 0), (x0 - pad, y0 - pad), sh.point(lambda v: int(v * a)))
        base.paste((255, 255, 255), (x0, y0), rounded_mask(w, h, 42).point(lambda v: int(v * a)))
        lay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        d.ellipse((34 * S, (h / 2 - 9) * S, 52 * S, (h / 2 + 9) * S), fill=self.accent + (int(255 * a),))
        bb = f.getbbox(text); d.text((70 * S, (h * S - (bb[3] + bb[1])) / 2), text, font=f, fill=self.ink + (int(255 * a),))
        lay = lay.reduce(S); base.paste(lay, (x0, y0), lay)

    def cta(self, base, text, cx, y, a):
        if a <= 0.004: return
        f = self.F["cta"]; tw = f.getlength(text) / S; w, h = int(tw + 96), 78
        x0 = int(cx - w / 2); y0 = int(y)
        g = gradient_h(w, h, self.hero); base.paste(g, (x0, y0), rounded_mask(w, h, 39).point(lambda v: int(v * a)))
        lay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0)); bb = f.getbbox(text)
        ImageDraw.Draw(lay).text(((w * S - f.getlength(text)) / 2, (h * S - (bb[3] + bb[1])) / 2), text, font=f, fill=(255, 255, 255, int(255 * a)))
        lay = lay.reduce(S); base.paste(lay, (x0, y0), lay)

    # ---------------- timeline
    def frame(self, t):
        i = max(k for k, sc in enumerate(self.scenes) if sc["start"] <= t + 1e-9) if t > 0 else 0
        sc = self.scenes[i]; u = t - sc["start"]
        cur = self.scene(i, u)
        if i > 0 and u < PUSH:
            prev = self.scene(i - 1, t - self.scenes[i - 1]["start"])
            p = e_io(u / PUSH); off = int(W * p)
            out = Image.new("RGB", (W, H)); out.paste(prev, (-off, 0)); out.paste(cur, (W - off, 0))
            return out
        if i >= 2:                                   # free finished video readers
            for k in [k for k in self.clips if k[0] < i - 1]: self.clips.pop(k).close()
        return cur

# ---------------------------------------------------------------- auto plan
def auto_plan(c, media):
    """Build scenes from media + copy when the job has no explicit "scenes"."""
    cp = c.get("copy", {}); beats = list(cp.get("captions", []))
    idx = list(range(len(media)))
    role = {i: (m.spec.get("role") or "") for i, m in enumerate(media)}
    group = next((i for i in idx if role[i] == "group"), None)
    hero = next((i for i in idx if role[i] == "hero"), None)
    pool = [i for i in idx if i not in (group,)]
    scenes = []
    first = hero if hero is not None else pool[0]
    scenes.append(dict(type="title", media=[first], kicker=cp.get("kicker", ""), headline=cp["title"], sub=cp.get("sub")))
    pool.remove(first) if first in pool else None
    if cp.get("quote") and pool:
        q = next((i for i in pool if role[i] == "quote"), None)
        if q is None: q = next((i for i in pool if media[i].portrait), pool[0])
        pool.remove(q)
        scenes.append(dict(type="quote", media=[q], quote=cp["quote"], by=cp.get("quote_by", "")))
    portraits = [i for i in pool if media[i].portrait]; lands = [i for i in pool if not media[i].portrait]
    body = []
    while len(portraits) >= 3 and len(portraits) % 2 == 1:
        body.append(("trio", portraits[:3])); portraits = portraits[3:]
    while len(portraits) >= 2:
        body.append(("duo", portraits[:2])); portraits = portraits[2:]
    for i in lands: body.append(("full", [i]))
    if portraits: body.append(("statement", portraits[:1]))
    order = []                                       # alternate layouts
    while body:
        order.append(body.pop(0))
        if body: order.append(body.pop(-1))
    for ty, ms in order:
        cap = beats.pop(0) if beats else ""
        if ty == "statement": scenes.append(dict(type="statement", media=ms, headline=cap or cp.get("title", "")))
        else: scenes.append(dict(type=ty, media=ms, caption=cap))
    if cp.get("list"):
        scenes.append(dict(type="list", media=[], kicker=cp["list"].get("kicker", ""), headline=cp["list"]["headline"], items=cp["list"]["items"][:5]))
    if cp.get("stat"):
        gm = group if group is not None else (lands[0] if lands else idx[-1])
        scenes.append(dict(type="stat", media=[gm], kicker=cp["stat"].get("kicker", ""), number=cp["stat"]["number"], line=cp["stat"]["line"]))
    elif group is not None:
        scenes.append(dict(type="full", media=[group], caption=cp.get("helped", "")))
    e = cp.get("end", {})
    scenes.append(dict(type="end", kicker=e.get("kicker", ""), headline=e.get("headline", cp["title"]), sub=e.get("sub"), cta=e.get("cta")))
    return scenes

# ---------------------------------------------------------------- audio
def make_audio(r, out_wav):
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; T = r.total; N = int((T + 1.5) * SR); rng = np.random.default_rng(5); ta = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, k: sosfilt(butter(2, f, k, fs=SR, output="sos"), x)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig))
        if j <= i: return
        s = sig[:j - i] * g; L[i:j] += s * (1 - max(0, pan)); R[i:j] += s * (1 + min(0, pan))
    BAR = 4 * BEAT; end_t = r.scenes[-1]["start"]
    prog_ = [[48, 55, 60, 64, 67], [43, 55, 59, 62, 67], [45, 57, 60, 64, 69], [41, 53, 57, 60, 65]]   # C G Am F
    tt = np.arange(int(.35 * SR)) / SR
    kick = np.sin(2*np.pi*np.cumsum(50 + 110*np.exp(-tt/.02))/SR) * np.exp(-tt/.16)
    tc = np.arange(int(.22 * SR)) / SR
    clap = filt(rng.standard_normal(len(tc)), [1000, 4000], "band") * (np.exp(-tc/.05) + 0.6*np.exp(-np.maximum(0, tc - .012)/.03)*(tc > .012))
    def hat(d=.05): th = np.arange(int(.12 * SR)) / SR; return filt(rng.standard_normal(len(th)), 7500, "high") * np.exp(-th / d)
    def pluck(m, dur=0.35):
        t_ = np.arange(int(dur * SR)) / SR; f = mtof(m)
        s = sum(np.sin(2*np.pi*f*k*t_) / k for k in range(1, 6)) * np.exp(-t_ / 0.12)
        return filt(s, 3500, "low")
    def bass(m, dur):
        t_ = np.arange(int(dur * SR)) / SR; f = mtof(m)
        s = np.sin(2*np.pi*f*t_) + 0.3*np.sign(np.sin(2*np.pi*f*t_)); s = filt(s, 600, "low")
        return s * np.minimum(1, t_/.005) * np.exp(-t_/0.4)
    nbeats = int(math.ceil(end_t / BEAT)) + 4
    for b in range(nbeats):
        t0 = b * BEAT; ch = prog_[int(t0 // BAR) % 4]
        intro = t0 < 2 * BEAT
        if t0 < end_t + 2 * BAR:
            if not intro: add(kick, t0, 0.55)
            if b % 2 == 1 and not intro: add(clap, t0, 0.20, 0.05)
            add(hat(), t0 + BEAT / 2, 0.08, -0.25); add(hat(.02), t0 + BEAT / 4, 0.03, 0.25); add(hat(.02), t0 + 3 * BEAT / 4, 0.03, 0.25)
            for k8 in (0, 0.5):
                add(bass(ch[0] - 12, BEAT / 2), t0 + k8 * BEAT, 0.30)
            add(pluck(ch[[1, 2, 3, 4][b % 4]] + 12), t0 + BEAT / 2, 0.10, (-0.3, 0.3)[b % 2])
    # pad under everything
    pad = np.zeros(N)
    for bar in range(int(math.ceil((end_t + 2 * BAR) / BAR))):
        n = int((BAR + 0.6) * SR); t_ = np.arange(n) / SR; ch = prog_[bar % 4]
        env = np.minimum(1, t_ / 0.3) * np.exp(-np.maximum(0, t_ - BAR) / 0.3)
        s = sum(np.sin(2*np.pi*mtof(m + 12)*t_) for m in ch[1:]) * env
        i = int(bar * BAR * SR); j = min(N, i + n); pad[i:j] += s[:j - i]
    pad = filt(pad / max(1e-6, np.abs(pad).max()), 2500, "low"); L += pad * 0.06; R += pad * 0.06
    # transitions, pops, ticks, end hit
    def whoosh(d=0.45):
        n = int(d * SR); x = rng.standard_normal(n); out = np.zeros(n)
        for i in range(0, n, 1200):
            fc = 600 * (5000 / 600) ** (i / n); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        return out * np.sin(np.pi * np.linspace(0, 1, n)) ** 2 / max(1e-6, np.abs(out).max())
    tp = np.arange(int(.08 * SR)) / SR; pop = np.sin(2*np.pi*np.cumsum(700 + 900*tp/tp[-1])/SR) * np.exp(-tp/.025)
    for sc in r.scenes[1:]: add(whoosh(), sc["start"] - 0.15, 0.14)
    for sc in r.scenes:
        if sc["type"] in ("duo", "trio", "full") and sc.get("caption"): add(pop, sc["start"] + 0.45, 0.16)
        if sc["type"] == "list":
            for j in range(len(sc.get("items", []))): add(pop, sc["start"] + 0.9 + j * BEAT, 0.16, (-0.2, 0.2)[j % 2])
        if sc["type"] == "stat":
            for k in range(14):
                tk = sc["start"] + 0.25 + 1.35 * (1 - (1 - k / 14) ** 0.5)
                ti = np.arange(int(.03 * SR)) / SR; add(np.sin(2*np.pi*2600*ti)*np.exp(-ti/.006), tk, 0.06)
    th = np.arange(int(2.5 * SR)) / SR
    hit = np.sin(2*np.pi*np.cumsum(45 + 60*np.exp(-th/.05))/SR) * np.exp(-th/.7)
    add(hit, end_t, 0.45)
    for m in (72, 76, 79, 84):
        add(np.sin(2*np.pi*mtof(m)*th) * np.exp(-th/1.2) * 0.25, end_t, 0.12)
    fade = np.clip((T + 0.1 - ta) / 1.2, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = out_wav + ".raw.wav"; sf.write(raw, mix[:int(T * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=-0.3dB,aresample=192000,alimiter=limit=0.80:attack=2:release=60:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    os.remove(raw)

def render(cfg):
    r = Reel(cfg)
    out = r.cfg.get("output", "recap_16x9.mp4"); out = out if os.path.isabs(out) else os.path.join(r.base, out)
    tmp = tempfile.mkdtemp(); vid, wav = os.path.join(tmp, "v.mp4"), os.path.join(tmp, "a.wav")
    make_audio(r, wav)
    n = int(round(r.total * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 90 == 0: print(f"frame {i}/{n}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("wrote", out, f"{r.total:.2f}s")

if __name__ == "__main__":
    cmd, cfg = sys.argv[1], sys.argv[2]
    if cmd == "plan":
        r = Reel(cfg)
        for sc in r.scenes:
            print(f"{sc['start']:6.2f}s  {sc['type']:<9} media={sc.get('media', [])}  "
                  + " | ".join(str(sc.get(k)) for k in ("headline", "caption", "quote", "number") if sc.get(k)))
        print(f"total {r.total:.2f}s")
    elif cmd == "stills":
        r = Reel(cfg)
        ts = [float(x) for x in sys.argv[3:]] or [sc["start"] + min(sc["dur"] - 0.05, 1.8) for sc in r.scenes]
        ims = []
        for t in sorted(ts): ims.append(r.frame(t).resize((480, 270)))
        sh = Image.new("RGB", (480 * 4, 270 * math.ceil(len(ims) / 4)), "white")
        for k, im in enumerate(ims): sh.paste(im, ((k % 4) * 480, (k // 4) * 270))
        p = os.path.join(r.base, "stills_16x9.png"); sh.save(p); print("wrote", p)
    elif cmd == "render": render(cfg)
