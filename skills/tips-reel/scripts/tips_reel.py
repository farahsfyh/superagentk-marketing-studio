#!/usr/bin/env python3
"""Three tips reel, 16:9: Brand profile + topic -> hook, 3 tips, sign-off over 1-4 photos, with music (25 s).

  python3 tips_reel.py stills job.json [t ...]
  python3 tips_reel.py render job.json

Timeline (120 BPM, beat 0.5 s)
  0.0  hook   handwritten question, then kicker + title; title word underlined by hand   8 beats
  4.0  tip 1  photo card is dealt onto the table; giant outlined number; headline pops in;
              handwritten note writes itself on, with an arrow to the photo              12 beats
 10.0  tip 2  same rhythm, new card lands on top of the old one                           12 beats
 16.0  tip 3                                                                              12 beats
 22.0  outro  sign-off words slam in on three beats (+ Brand profile logo/CTA/contact)    6 beats
Photos by count: 1 -> [1,1,1,1]  2 -> [1,2,1,2]  3 -> [1,2,3,1]  4 -> [1,2,3,4] for hook/tip1/tip2/tip3 (outro keeps tip 3's card).
"""
import json, math, os, subprocess, sys, tempfile
from pathlib import Path
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

W, H, FPS, S = 1920, 1080, 30, 2
BEAT = 0.5
T_TIPS = [4.0, 10.0, 16.0]; T_OUT = 22.0; T_END = 25.0
DEAL = 0.55
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FD = os.path.join(HERE, "fonts")
INTER = "/usr/share/fonts/opentype/inter/"

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)
def e_out(p, k=3): return 1 - (1 - p) ** k
def e_in(p): return p ** 3
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def back_out(p, s=1.6): p = clamp(p) - 1; return 1 + p * p * ((s + 1) * p + s)
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

FONT_MAP = {   # Brand profile "Font" -> heading font file (body text keeps the template's handwriting + sans)
    "Clean sans": INTER + "Inter-Bold.otf", "Display bold": INTER + "Inter-ExtraBold.otf", "Modern sans": INTER + "Inter-SemiBold.otf",
    "Friendly sans": os.path.join(FD, "Poppins-Bold.ttf"), "Editorial serif": os.path.join(FD, "Cormorant-SemiBold.ttf"),
    "Classic serif": "/usr/share/fonts/truetype/crosextra/Caladea-Bold.ttf",
}
CARD = 800                                   # card photo size (square)

class Reel:
    def __init__(self, path):
        self.base = os.path.dirname(os.path.abspath(path)); c = self.cfg = json.loads(Path(path).read_text(encoding="utf-8"))
        p = lambda f: f if os.path.isabs(f) else os.path.join(self.base, f)
        bp = c.get("brand_profile", {}) or {}
        if isinstance(bp, str): bp = json.loads(Path(p(bp)).read_text(encoding="utf-8"))
        self.bp = bp
        ph = c["photos"][:4]
        if not ph: raise SystemExit("need 1-4 photos")
        self.imgs = [ImageOps.exif_transpose(Image.open(p(x["file"] if isinstance(x, dict) else x))).convert("RGB") for x in ph]
        self.focus = [tuple((x.get("focus") if isinstance(x, dict) else None) or (im.width / 2, im.height / 2)) for x, im in zip(ph, self.imgs)]
        self.slot = {1: [0, 0, 0, 0], 2: [0, 1, 0, 1], 3: [0, 1, 2, 0], 4: [0, 1, 2, 3]}[len(self.imgs)]
        col = bp.get("colours") or bp.get("colors") or {}; th = c.get("theme", {})
        g = lambda k, d: hexrgb(col.get(k) or th.get(k) or d)
        self.bg = g("background", "#1A110B"); self.text = g("text", "#FFF4E6"); self.accent = g("accent", "#F5A524")
        self.accent2 = hexrgb(th.get("accent_2", "#E2462F")); self.muted = tuple(int(a * .6 + b * .4) for a, b in zip(self.text, self.bg))
        head = FONT_MAP.get(bp.get("font") or "", os.path.join(FD, "Poppins-Bold.ttf"))
        if bp.get("font") == "Chinese sans": head = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
        if c.get("font_path"):head=c["font_path"]
        if not os.path.exists(head):head=os.path.join(FD,"Poppins-Bold.ttf")
        hf = lambda px: ImageFont.truetype(head,int(px*S),index=0)
        inter=lambda px:ImageFont.truetype(os.path.join(HERE,"../../assets/fonts/Inter.ttf"),int(px*S))
        self.F = {"h": hf(92), "title": hf(104), "num": ImageFont.truetype(os.path.join(FD, "Poppins-Bold.ttf"), 300 * S),
                  "kick": inter(26), "hand": ImageFont.truetype(os.path.join(FD, "Caveat-Bold.ttf"), 64 * S),
                  "handbig": ImageFont.truetype(os.path.join(FD, "Caveat-Bold.ttf"), 84 * S), "out": hf(120), "small": inter(28)}
        if c.get("cjk"):
            self.F.update(hand=hf(64),handbig=hf(84),kick=hf(26),small=hf(28))
        self.total=T_END
        self.logo = None
        if bp.get("logo") and os.path.exists(p(bp["logo"])): self.logo = Image.open(p(bp["logo"])).convert("RGBA")
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xx - 1360) / 1100) ** 2 + ((yy - 540) / 800) ** 2)
        a = np.array(self.bg, np.float32) * (1 + 0.55 * np.clip(1 - d, 0, 1)[..., None] ** 1.5)
        self.ground = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        self.rng = np.random.default_rng(3)

    # ---------------- cards
    def photo(self, slot, z):
        i = self.slot[slot]; im = self.imgs[i]; fx, fy = self.focus[i]
        if self.cfg.get("safe_fit"):
            photo=ImageOps.contain(im,(CARD,CARD),Image.Resampling.LANCZOS)
            card=Image.new("RGB",(CARD,CARD),self.bg);card.paste(photo,((CARD-photo.width)//2,(CARD-photo.height)//2));return card
        if slot > 0 and self.slot[slot] == self.slot[0]: z *= 1.25         # repeated photo -> tighter crop
        K = max(CARD / im.width, CARD / im.height) * z; cw = CARD / K
        sx = clamp(fx - cw / 2, 0, im.width - cw); sy = clamp(fy - cw / 2, 0, im.height - cw)
        return im.transform((CARD, CARD), Image.EXTENT, (sx, sy, sx + cw, sy + cw), resample=Image.BICUBIC)

    def card_img(self, slot, t, t0):
        z = 1.0 + 0.06 * clamp((t - t0) / 7.0)
        ph = self.photo(slot, z); b = 14
        card = Image.new("RGBA", (CARD + 2 * b, CARD + 2 * b), self.text + (255,))
        card.paste(ph, (b, b))
        return card

    def deal(self, base, slot, t, t0, angle, under=0.0):
        """paste a card dealt at t0: flies in from the lower right, rotating, then rests (and sinks when covered)."""
        p = e_out(prog(t, t0, t0 + DEAL), 3)
        if p <= 0: return
        card = self.card_img(slot, t, t0)
        rot = angle + (1 - p) * 14 + under * -3
        cx = 1360 + (1 - p) * 700 - under * 40; cy = 540 + (1 - p) * 260 + under * 18
        sc = 1.0 - under * 0.06
        card = card.resize((int(card.width * sc), int(card.height * sc)), Image.BICUBIC).rotate(rot, resample=Image.BICUBIC, expand=True)
        if under > 0:
            dark = Image.new("RGBA", card.size, (0, 0, 0, int(150 * under))); dark.putalpha(Image.fromarray((np.asarray(card.getchannel("A"), np.float32) * 0.55 * under).astype(np.uint8)))
            card.alpha_composite(dark)
        sh = card.getchannel("A").filter(ImageFilter.GaussianBlur(26)).point(lambda v: int(v * 0.6))
        x0, y0 = int(cx - card.width / 2), int(cy - card.height / 2)
        base.paste((0, 0, 0), (x0 + 14, y0 + 30), sh)
        base.paste(card, (x0, y0), card)

    # ---------------- text helpers
    def words(self, line):
        if self.cfg.get("plain_copy"):
            return [(word,word in self.cfg.get("emphasis",[])) for word in (re.findall(r"[\u3400-\u9fff]\s*|[^\s\u3400-\u9fff]+\s*",line) if self.cfg.get("cjk") else line.split())]
        out, on = [], False
        for part in line.split("*"):
            for w_ in part.split(): out.append((w_, on))
            on = not on
        return out

    def wrap(self, line, f, maxw):
        rows, cur, cw = [], [], 0
        for w_, em in self.words(line):
            if cur and cw + f.getlength(w_) > maxw * S: rows.append(cur); cur, cw = [], 0
            cur.append((w_, em)); cw += f.getlength(w_ + ("" if self.cfg.get("cjk") else " "))
        if cur: rows.append(cur)
        return rows

    def pop_words(self, d, rows, f, x, y, t, tin, step=0.08, alpha_out=1.0):
        """words pop in one by one with a small overshoot; returns (bottom y, rects of emphasised words)."""
        lh = f.size / S * 1.08; wi = 0; ems = []
        for r, row in enumerate(rows):
            xx = x * S
            for w_, em in row:
                pa = prog(t, tin + wi * step, tin + wi * step + 0.28); wi += 1
                if pa > 0:
                    sc = back_out(pa); a = clamp(pa * 3) * alpha_out
                    yy = y + r * lh + (1 - sc) * 40
                    d.text((xx, yy * S), w_, font=f, fill=(self.accent if em else self.text) + (int(255 * a),))
                    if em: ems.append((xx / S, y + r * lh + lh * 1.0, (xx + f.getlength(w_)) / S, tin + wi * step))
                xx += f.getlength(w_ + ("" if self.cfg.get("cjk") else " "))
        return y + lh * len(rows), ems

    def scribble(self, d, x0, y, x1, p, a, seed, width=7):
        """hand-drawn underline drawn on from left to right."""
        if p <= 0 or a <= 0: return
        r = np.random.default_rng(seed); n = 28
        xs = np.linspace(x0 - 6, x1 + 10, n); ys = y + np.sin(np.linspace(0, 3.2, n) + r.uniform(0, 3)) * 4 + np.linspace(0, 6, n)
        m = max(2, int(n * p))
        pts = [(xs[i] * S, ys[i] * S) for i in range(m)]
        d.line(pts, fill=self.accent2 + (int(255 * a),), width=width * S, joint="curve")

    def hand_note(self, base_ov, text, x, y, t, tin, a_out=1.0, arrow_to=None):
        """handwritten note revealed left-to-right like ink, optional hand-drawn arrow."""
        f=self.F["hand"]
        while f.getlength(text)>730*S and f.size>4*S:f=f.font_variant(size=f.size-2*S)
        tw=int(f.getlength(text))+20;th=int(f.size*1.4)
        p = e_io(prog(t, tin, tin + 0.15 + 0.045 * len(text)))
        if p <= 0: return
        lay = Image.new("RGBA", (tw, th), (0, 0, 0, 0)); ImageDraw.Draw(lay).text((0, 0), text, font=f, fill=self.accent + (255,))
        cut = int(tw * p); mask = Image.new("L", (tw, th), 0); ImageDraw.Draw(mask).rectangle((0, 0, cut, th), fill=int(255 * a_out))
        mask = mask.filter(ImageFilter.GaussianBlur(6)); lay.putalpha(Image.fromarray((np.asarray(lay.getchannel("A"), np.float32) * np.asarray(mask, np.float32) / 255).astype(np.uint8)))
        base_ov.alpha_composite(lay, (int(x * S), int(y * S)))
        if arrow_to and p >= 1:
            pa = e_out(prog(t, tin + 0.15 + 0.045 * len(text), tin + 0.5 + 0.045 * len(text)))
            if pa > 0:
                d = ImageDraw.Draw(base_ov)
                sx, sy = x + tw / S + 14, y + th / S * 0.45; ex, ey = arrow_to
                cx, cy = (sx + ex) / 2, min(sy, ey) - 70
                pts = []
                for k in range(int(30 * pa) + 1):
                    u = k / 30; px = (1 - u) ** 2 * sx + 2 * (1 - u) * u * cx + u * u * ex; py = (1 - u) ** 2 * sy + 2 * (1 - u) * u * cy + u * u * ey
                    pts.append((px * S, py * S))
                if len(pts) > 1: d.line(pts, fill=self.accent + (int(255 * a_out),), width=5 * S, joint="curve")
                if pa >= 1:
                    ang = math.atan2(ey - cy, ex - cx)
                    for da in (2.6, -2.6):
                        d.line((ex * S, ey * S, (ex + 26 * math.cos(ang + da)) * S, (ey + 26 * math.sin(ang + da)) * S), fill=self.accent + (int(255 * a_out),), width=5 * S)

    def tracked(self, d, s, f, x, y, col, a, track=5):
        if a <= 0.004 or not s: return
        while sum(f.getlength(ch) for ch in s)+track*S*(len(s)-1)>750*S and f.size>4*S:
            f=f.font_variant(size=f.size-2*S);track*=.9
        xx = x * S
        for ch in s: d.text((xx, y * S), ch, font=f, fill=col + (int(255 * a),)); xx += f.getlength(ch) + track * S

    # ---------------- frame
    def frame(self, t):
        c = self.cfg; base = self.ground.copy()
        # cards: each tip's card lands on top of the previous one, which sinks and fades
        angles = [-2.5, 2.2, -1.8, 2.6]; starts = [0.15] + T_TIPS
        for k in range(4):
            if t < starts[k]: break
            nxt = starts[k + 1] if k + 1 < 4 else None
            under = e_io(prog(t, nxt, nxt + DEAL)) if nxt is not None else 0.0
            if nxt is not None and t > nxt + DEAL + 0.8: continue
            if under > 0 and k + 2 < 4 and t > starts[k + 2]: continue
            self.deal(base, k, t, starts[k], angles[k], under)
        ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        X = 140; MAXW = 760
        # ---- hook
        hk = c["hook"]
        if t < T_TIPS[0] + 0.4:
            q = e_in(prog(t, T_TIPS[0] - 0.05, T_TIPS[0] + 0.3)); ao = 1 - q
            if hk.get("question"):
                self.hand_note(ov, hk["question"], X, 250 - q * 40, t, 0.2, ao)
            self.tracked(d, (hk.get("kicker") or "").upper(), self.F["kick"], X, 380 - q * 40, self.accent, e_out(prog(t, 1.0, 1.3)) * ao, 5)
            f=self.fitted(hk["title"],self.F["title"],MAXW)
            rows = self.wrap(hk["title"],f,MAXW)
            bot, ems = self.pop_words(d, rows, f, X, 425 - q * 40, t, 1.15, 0.1, ao)
            for x0, y, x1, tw in ems: self.scribble(d, x0, y, x1, e_io(prog(t, tw + 0.25, tw + 0.7)), ao, 7)
            if hk.get("sub"):
                a = e_out(prog(t, 2.2, 2.6)) * ao
                if a > 0.004: d.text((X * S, (bot + 28 - q * 40) * S), hk["sub"], font=self.small(), fill=self.muted + (int(255 * a),))
        # ---- tips
        for i, tip in enumerate(c["tips"][:3]):
            t0 = T_TIPS[i]; t1 = T_TIPS[i + 1] if i < 2 else T_OUT
            if not (t0 - 0.01 <= t < t1 + 0.4): continue
            q = e_in(prog(t, t1 - 0.05, t1 + 0.3)); ao = 1 - q; dy = -q * 40
            # giant outlined number behind the copy
            pn = prog(t, t0 + 0.1, t0 + 0.5)
            if pn > 0:
                fn = self.F["num"].font_variant(size=int(self.F["num"].size * (0.85 + 0.15 * back_out(pn))))
                bb = fn.getbbox(str(i + 1))
                d.text(((X - 10) * S - bb[0], (300 + dy) * S - bb[3]), str(i + 1), font=fn, fill=(0, 0, 0, 0), stroke_width=3 * S, stroke_fill=self.accent + (int(150 * clamp(pn * 2) * ao),))
            self.tracked(d, f"{c.get('tip_label','TIP')} {i + 1}", self.F["kick"], X, 330 + dy, self.accent, e_out(prog(t, t0 + 0.25, t0 + 0.5)) * ao, 6)
            f=self.fitted(tip["headline"],self.F["h"],MAXW)
            rows = self.wrap(tip["headline"],f,MAXW)
            bot, ems = self.pop_words(d, rows, f, X, 372 + dy, t, t0 + 0.35, 0.09, ao)
            for x0, y, x1, tw in ems: self.scribble(d, x0, y, x1, e_io(prog(t, tw + 0.2, tw + 0.6)), ao, 11 + i)
            if tip.get("note"):
                self.hand_note(ov, tip["note"], X, bot + 30 + dy, t, t0 + 1.3, ao, arrow_to=(948, 640 + dy) if tip.get("arrow", True) else None)
            # progress dots
            for k in range(3):
                cx = X + 12 + k * 34; cy = 960
                r = 8 if k <= i else 6; col = (self.accent if k <= i else self.muted) + (int(255 * ao),)
                d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), fill=col)
        # ---- outro
        if t >= T_OUT - 0.01:
            o = c.get("outro", {}); words = (o.get("words") or "").split()
            y = 330 if not (self.logo or self.bp.get("default_cta")) else 270
            for k, w_ in enumerate(words[:4]):
                tk = T_OUT + 0.25 + k * BEAT; pa = prog(t, tk, tk + 0.18)
                if pa <= 0: continue
                f=self.F["out"]
                while f.getlength(w_)*1.35>750*S and f.size>4*S:f=f.font_variant(size=f.size-2*S)
                sc = 1.35 - 0.35 * e_out(pa)
                fk = f.font_variant(size=int(f.size * sc)); col = self.accent if k == len(words) - 1 else self.text
                d.text((X * S, (y + k * 128 - (sc - 1) * 50) * S), w_, font=fk, fill=col + (int(255 * clamp(pa * 3)),))
            yb = y + len(words[:4]) * 128 + 30
            cta = self.bp.get("default_cta"); cont = self.bp.get("contact", {}) or {}
            parts = [cont.get(x) for x in ("website", "whatsapp", "phone") if cont.get(x)]
            a = e_out(prog(t, T_OUT + 1.8, T_OUT + 2.2))
            if cta and a > 0.004:
                f=self.line_font(cta,self.F["kick"].font_variant(size=34*S))
                d.text((X*S,yb*S),cta,font=f,fill=self.text+(int(255*a),));yb+=56
            if parts and a > 0.004:
                line=" · ".join(parts);f=self.line_font(line,self.small())
                d.text((X*S,yb*S),line,font=f,fill=self.muted+(int(255*a),));yb+=50
            if self.logo is not None and a > 0.004:
                hh=int(min(70,600*self.logo.height/self.logo.width));lw=int(self.logo.width*hh/self.logo.height);lg=self.logo.resize((lw*S,hh*S),Image.LANCZOS)
                plate = Image.new("RGBA", ((lw + 40) * S, (hh + 30) * S), (0, 0, 0, 0)); ImageDraw.Draw(plate).rounded_rectangle((0, 0, plate.width - 1, plate.height - 1), radius=18 * S, fill=(255, 255, 255, int(235 * a)))
                lg.putalpha(lg.getchannel("A").point(lambda v: int(v * a))); plate.alpha_composite(lg, (20 * S, 15 * S))
                ov.alpha_composite(plate, (X * S, int((yb + 10) * S)))
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S))
        # micro camera shake on the outro slams
        sh = sum(math.exp(-((t - (T_OUT + 0.25 + k * BEAT)) / 0.05) ** 2) for k in range(3)) * 6
        if sh > 0.5:
            base = base.transform(base.size, Image.AFFINE, (1, 0, math.sin(t * 90) * sh, 0, 1, math.cos(t * 77) * sh), resample=Image.BILINEAR)
        return base.convert("RGB")

    def line_font(self,line,font):
        while font.getlength(line)>750*S and font.size>2*S:font=font.font_variant(size=font.size-2*S)
        return font

    def fitted(self,line,font,width):
        while font.size>2*S and (len(self.wrap(line,font,width))>3 or any(sum(font.getlength(w+("" if self.cfg.get("cjk") else " ")) for w,_ in row)>width*S for row in self.wrap(line,font,width))):font=font.font_variant(size=font.size-2*S)
        return font

    def small(self): return self.F["small"]

# ---------------------------------------------------------------- music
def make_audio(r, out_wav):
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; T = T_END; N = int((T + 2) * SR); rng = np.random.default_rng(8); ta = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, k: sosfilt(butter(2, f, k, fs=SR, output="sos"), x)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig))
        if j <= i: return
        s_ = sig[:j - i] * g; L[i:j] += s_ * (1 - max(0, pan)); R[i:j] += s_ * (1 + min(0, pan))
    BAR = 4 * BEAT; S16 = BEAT / 4
    chords = [[45, 57, 61, 64, 68], [42, 54, 57, 61, 64], [38, 54, 57, 62, 66], [40, 56, 59, 64, 68]]   # Amaj7 F#m7 Dmaj7 E
    tt = np.arange(int(.32 * SR)) / SR; kick = np.sin(2*np.pi*np.cumsum(50 + 110*np.exp(-tt/.02))/SR) * np.exp(-tt/.15)
    tc = np.arange(int(.25 * SR)) / SR
    snare = filt(rng.standard_normal(len(tc)), [1500, 7000], "band") * np.exp(-tc/.06) + np.sin(2*np.pi*200*tc) * np.exp(-tc/.03) * 0.6
    def hat(d): th = np.arange(int(.1 * SR)) / SR; return filt(rng.standard_normal(len(th)), 8000, "high") * np.exp(-th / d)
    def bass(m, d):
        t_ = np.arange(int(d * SR)) / SR; f = mtof(m)
        return filt(np.sign(np.sin(2*np.pi*f*t_)) * 0.4 + np.sin(2*np.pi*f*t_), 900, "low") * np.minimum(1, t_/.004) * np.exp(-t_/0.2)
    def chop(ch):                                     # funky muted-guitar style chord chop
        t_ = np.arange(int(.14 * SR)) / SR
        s_ = sum(np.sign(np.sin(2*np.pi*mtof(m)*t_)) * 0.3 + np.sin(2*np.pi*mtof(m)*t_) for m in ch[1:])
        return filt(s_, [400, 3000], "band") * np.exp(-t_/0.04)
    bass_pat = [0, None, 0, 12, None, 0, 7, None]     # 8th-note pattern per bar (semitones from root)
    nb = int(T_OUT / BEAT) + 4
    for b in range(nb):
        t0 = b * BEAT; ch = chords[(b // 4) % 4]
        if t0 >= T_OUT + 2 * BEAT: break
        intro = b < 2
        if not intro:
            add(kick, t0, 0.5 if b % 2 == 0 else 0.35)
            if b % 2 == 1: add(snare, t0, 0.18, 0.05)
            for s16 in range(4): add(hat(.02 if s16 % 2 else .035), t0 + s16 * S16, 0.04 if s16 % 2 else 0.06, (-0.25, 0.25)[s16 % 2])
        for e8 in (0, 1):
            iv = bass_pat[(b % 4) * 2 + e8]
            if iv is not None and not intro: add(bass(ch[0] - 12 + iv, BEAT * 0.45), t0 + e8 * BEAT / 2, 0.30)
        add(chop(ch), t0 + BEAT / 2, 0.09, (-0.3, 0.3)[b % 2]); add(chop(ch), t0 + 3 * S16, 0.05, 0.2)
    def sweep(d, f0, f1, shape):
        n_ = int(d * SR); x = rng.standard_normal(n_); out = np.zeros(n_)
        for i in range(0, n_, 1200):
            fc = f0 * (f1 / f0) ** (i / n_); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        out *= shape(np.linspace(0, 1, n_)); return out / max(1e-6, np.abs(out).max())
    th_ = np.arange(int(.25 * SR)) / SR; thud = np.sin(2*np.pi*np.cumsum(90 + 120*np.exp(-th_/.02))/SR) * np.exp(-th_/.06)
    for ts in [0.15] + T_TIPS:                         # card deal: whoosh + soft landing thud
        add(sweep(DEAL, 2500, 600, lambda p: np.sin(np.pi * p) ** 2), ts, 0.10, 0.3); add(thud, ts + DEAL * 0.8, 0.25)
    def scratch(d):                                    # pen on paper for the handwritten notes
        n_ = int(d * SR); x = filt(rng.standard_normal(n_), [2500, 7000], "band")
        env = (0.6 + 0.4 * np.sin(2*np.pi*9*np.arange(n_)/SR)) * np.minimum(1, np.arange(n_)/(.02*SR)) * np.minimum(1, (n_-np.arange(n_))/(.05*SR))
        return x * env
    cfg = r.cfg
    if cfg["hook"].get("question"): add(scratch(0.15 + 0.045 * len(cfg["hook"]["question"])), 0.2, 0.05)
    for i, tip in enumerate(cfg["tips"][:3]):
        if tip.get("note"): add(scratch(0.15 + 0.045 * len(tip["note"])), T_TIPS[i] + 1.3, 0.05)
        tp = np.arange(int(.1 * SR)) / SR; add(np.sin(2*np.pi*np.cumsum(500 + 700*tp/tp[-1])/SR) * np.exp(-tp/.03), T_TIPS[i] + 0.1, 0.12)
    for k in range(3):                                 # outro slams
        tk = T_OUT + 0.25 + k * BEAT; add(kick, tk, 0.55); add(snare, tk, 0.22 + 0.04 * k)
    th2 = np.arange(int(2.8 * SR)) / SR
    for m in (57, 61, 64, 69, 73): add(np.sin(2*np.pi*mtof(m)*th2) * np.exp(-th2/1.1) * np.minimum(1, th2/.004), T_OUT + 0.25 + 3 * BEAT, 0.05)
    fade = np.clip((T + 0.1 - ta) / 1.0, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = out_wav + ".raw.wav"; sf.write(raw, mix[:int(T * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=2.0dB,aresample=192000,alimiter=limit=0.80:attack=2:release=60:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    os.remove(raw)

def render(path):
    r = Reel(path)
    out = r.cfg.get("output", "three_tips_16x9.mp4"); out = out if os.path.isabs(out) else os.path.join(r.base, out)
    tmp = tempfile.mkdtemp(); vid, wav = os.path.join(tmp, "v.mp4"), os.path.join(tmp, "a.wav")
    make_audio(r, wav)
    nf = int(round(T_END * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(nf):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 150 == 0: print(f"frame {i}/{nf}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG","ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("wrote", out)

if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "stills":
        r = Reel(path); ts = [float(x) for x in sys.argv[3:]] or [0.6, 2.2, 3.8, 4.3, 6.5, 9.5, 12.8, 18.8, 22.4, 23.0, 24.6]
        ims = [r.frame(x).resize((480, 270)) for x in ts]
        sh = Image.new("RGB", (480 * 4, 270 * math.ceil(len(ims) / 4)), "white")
        for k, im in enumerate(ims): sh.paste(im, ((k % 4) * 480, (k // 4) * 270))
        p = os.path.join(r.base, "stills.png"); sh.save(p); print("wrote", p)
    elif cmd == "render": render(path)
