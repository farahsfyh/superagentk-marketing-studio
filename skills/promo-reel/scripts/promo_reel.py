#!/usr/bin/env python3
"""Promo offer reel, 16:9: 1-4 photos + offer / date / how-to-claim in, a 15.5 s promo video with music out.

  python3 promo_reel.py stills job.json [t ...]
  python3 promo_reel.py render job.json

Timeline (120 BPM, beat 0.5 s; photo column on the right, copy on the left)
  0.0  hook        photo slot 1, question headline                       warm groove starts
  3.0  offer       photo slot 2, voucher card slides over the seam,
                   amount counts up and lands on beat 10 (5.0 s)         ticks, chime + shine
  7.0  date        photo slot 3, date headline + day chips pop          pops
 10.0  claim       photo slot 4, numbered steps + CTA button            pops, final hit
 15.5  end
Photo slots by image count: 1 -> [1,1,1,1]  2 -> [1,2,1,2]  3 -> [1,2,3,3]  4 -> [1,2,3,4]
"""
import io, json, math, os, re, subprocess, sys, tempfile
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, features

W, H, FPS, S = 1920, 1080, 30, 2
BEAT = 0.5
T_OFFER, T_LAND, T_DATE, T_CLAIM, T_END = 3.0, 5.0, 7.0, 10.0, 15.5
SCENES = [0.0, T_OFFER, T_DATE, T_CLAIM]
SLIDE = 0.5
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERIF = os.path.join(HERE, "fonts"); INTER = "/usr/share/fonts/opentype/inter/"
LN = {"features": ["lnum"]} if features.check("raqm") else {}
PANEL = (860, 0, 1920, 1080)
COL_X, COL_W = 130, 640

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)
def e_out(p, k=3): return 1 - (1 - p) ** k
def e_in(p): return p ** 3
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def back_out(p, s=1.4): p = clamp(p) - 1; return 1 + p * p * ((s + 1) * p + s)
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
@lru_cache(maxsize=16)
def lining_font_bytes(path):
    # On Windows without RAQM, bake the font's own lining-figure substitutions
    # into an in-memory cmap. No external DLL or replacement numeral design.
    from fontTools.ttLib import TTFont
    font = TTFont(path, fontNumber=0)
    mappings = {}
    if "GSUB" in font:
        table = font["GSUB"].table
        for record in table.FeatureList.FeatureRecord:
            if record.FeatureTag == "lnum":
                for index in record.Feature.LookupListIndex:
                    for subtable in table.LookupList.Lookup[index].SubTable:
                        mappings.update(getattr(subtable, "mapping", {}))
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap = {code: mappings.get(glyph, glyph) for code, glyph in table.cmap.items()}
    output = io.BytesIO()
    font.save(output)
    font.close()
    return output.getvalue()


def load_font(path, size):
    source = path if LN else io.BytesIO(lining_font_bytes(path))
    return ImageFont.truetype(source, size)



def inter(w, px):
    bundled=os.path.abspath(os.path.join(HERE,"../../assets/fonts/Inter.ttf"))
    f=load_font(INTER + f"Inter-{w}.otf" if os.path.exists(INTER + f"Inter-{w}.otf") else bundled,int(px*S))
    try:
        f.set_variation_by_axes([{"Medium":500,"SemiBold":600,"Bold":700,"ExtraBold":800}.get(w,500) if b"Weight" in a["name"] else a["default"] for a in f.get_variation_axes()])
    except (OSError,AttributeError):pass
    return f
def serif(name, px): return load_font(os.path.join(SERIF, f"Cormorant-{name}.ttf"), int(px * S))

def gradient_h(w, h, cols):
    cols = [np.array(c, np.float32) for c in cols]; xs = np.linspace(0, 1, max(2, int(w)))
    seg = (len(cols) - 1) * xs; i = np.minimum(seg.astype(int), len(cols) - 2); f = (seg - i)[:, None]
    row = np.array([cols[a] for a in i]) * (1 - f) + np.array([cols[a + 1] for a in i]) * f
    return Image.fromarray(np.repeat(row[None], int(h), 0).astype(np.uint8))

_masks = {}
def rmask(w, h, r):
    k = (int(w), int(h), int(r))
    if k not in _masks:
        m = Image.new("L", (int(w) * S, int(h) * S), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, int(w) * S - 1, int(h) * S - 1), radius=r * S, fill=255)
        _masks[k] = m.reduce(S)
    return _masks[k]

class Reel:
    def __init__(self, path):
        self.base = os.path.dirname(os.path.abspath(path))
        with open(path, encoding="utf-8") as source:
            c = self.cfg = json.load(source)
        p = lambda f: f if os.path.isabs(f) else os.path.join(self.base, f)
        imgs = c["images"][:4]
        if not imgs: raise SystemExit("need 1-4 images")
        self.imgs = [ImageOps.exif_transpose(Image.open(p(f["file"] if isinstance(f, dict) else f))).convert("RGB") for f in imgs]
        self.focus = [tuple((f.get("focus") if isinstance(f, dict) else None) or (im.width / 2, im.height / 2)) for f, im in zip(imgs, self.imgs)]
        self.slots = {1: [0, 0, 0, 0], 2: [0, 1, 0, 1], 3: [0, 1, 2, 2], 4: [0, 1, 2, 3]}[len(self.imgs)]
        th = c.get("theme", {})
        g = lambda k, d: hexrgb(th.get(k, d))
        self.bg = g("background", "#F6EEE3"); self.ink = g("ink", "#2B2119"); self.sub = g("sub", "#7A6A5A")
        self.accent = g("accent", "#7A4A2A"); self.card = g("card", "#2F241C"); self.on_card = g("on_card", "#F6EEE3")
        self.gold = [hexrgb(x) for x in th.get("gold", ["#B8893E", "#EBCB86", "#B8893E"])]
        self.F = {"kick": inter("SemiBold", 24), "h1": serif("SemiBold", 96), "h1i": serif("SemiBoldItalic", 96),
                  "h2": serif("SemiBold", 84), "h2i": serif("SemiBoldItalic", 84), "body": inter("Medium", 32),
                  "chip": inter("Bold", 30), "step": inter("SemiBold", 32), "stepb": inter("ExtraBold", 32),
                  "num": inter("Bold", 30), "cta": inter("Bold", 36), "vlabel": inter("SemiBold", 22),
                  "amount": serif("SemiBold", 190), "cond": inter("Medium", 26)}
        if c.get("font_path"):
            self.F = {name: load_font(c["font_path"], f.size) for name,f in self.F.items()}
        bgimg = Image.new("RGB", (W, H), self.bg)
        glow = Image.new("L", (W, H), 0); ImageDraw.Draw(glow).ellipse((-400, -500, 900, 600), fill=60)
        self.bgimg = Image.composite(Image.new("RGB", (W, H), (255, 250, 242)), bgimg, glow.filter(ImageFilter.GaussianBlur(160)))

    # ---------------- photos
    def photo(self, slot, z):
        i = self.slots[slot]; im = self.imgs[i]; fx, fy = self.focus[i]
        x0, y0, x1, y1 = PANEL; rw, rh = x1 - x0, y1 - y0
        if self.cfg.get('safe_fit'):
            photo=ImageOps.contain(im,(int(rw*.92),int(rh*.92)),Image.Resampling.LANCZOS)
            out=Image.new('RGB',(rw,rh),self.bg)
            out.paste(photo,((rw-photo.width)//2,(rh-photo.height)//2))
            return out
        K = max(rw / im.width, rh / im.height) * z; cw, ch = rw / K, rh / K
        sx = clamp(fx - cw / 2, 0, im.width - cw); sy = clamp(fy - ch / 2, 0, im.height - ch)
        return im.transform((rw, rh), Image.EXTENT, (sx, sy, sx + cw, sy + ch), resample=Image.BICUBIC)

    def zoom(self, k, t):
        t0 = SCENES[k]; t1 = SCENES[k + 1] if k + 1 < 4 else T_END
        return 1.0 + 0.07 * prog(t, t0, t1 + SLIDE)

    def photos(self, base, t):
        k = max(i for i, s in enumerate(SCENES) if s <= t)
        x0, y0 = PANEL[0], PANEL[1]
        if t < 0.7:                                   # opening: column wipes in from the right
            p = e_out(prog(t, 0, 0.7)); img = self.photo(0, self.zoom(0, t))
            off = int((1 - p) * (W - x0)); base.paste(img, (x0 + off, y0)); return
        same = k > 0 and self.slots[k] == self.slots[k - 1]
        if k > 0 and t - SCENES[k] < SLIDE and not same:
            p = e_io(prog(t, SCENES[k], SCENES[k] + SLIDE))
            old = self.photo(k - 1, self.zoom(k - 1, t)); new = self.photo(k, self.zoom(k, t))
            base.paste(old, (x0, int(y0 - p * 160)))
            dim = Image.new("RGB", old.size, (0, 0, 0)); base.paste(dim, (x0, y0), Image.new("L", old.size, int(90 * p)))
            base.paste(new, (x0, int(y0 + (1 - p) * H)))
        else:
            if same: z = 1.0 + 0.07 * prog(t, SCENES[k - 1], T_END)     # one continuous push when a photo repeats
            else: z = self.zoom(k, t)
            base.paste(self.photo(k, z), (x0, y0))

    # ---------------- text
    def rich(self, d, x, y, line, f, fi, a, col=None):
        on = False; xx = x * S
        for part in line.split("*"):
            if part:
                ff = fi if on else f; c = self.accent if on else (col or self.ink)
                d.text((xx, y * S), part, font=ff, fill=c + (int(255 * a),), **LN); xx += ff.getlength(part, **LN)
            on = not on

    def tracked(self, d, s, f, x, y, col, a, track=4):
        if a <= 0.004: return
        xx = x * S
        for ch in s:
            d.text((xx, y * S), ch, font=f, fill=col + (int(255 * a),)); xx += f.getlength(ch) + track * S

    def anim(self, t, t_in, t_out, k=0):
        p = e_out(prog(t, t_in + 0.07 * k, t_in + 0.07 * k + 0.45)); q = e_in(prog(t, t_out, t_out + 0.28)) if t_out else 0
        return p * (1 - q), (1 - p) * 30 - q * 24

    def headline(self, d, t, t_in, t_out, kicker, text, top, big=True):
        f, fi = (self.F["h1"], self.F["h1i"]) if big else (self.F["h2"], self.F["h2i"])
        lines = text.split("\n")
        widest=max((f.getlength(line.replace('*','')) for line in lines),default=0)
        if widest>COL_W*S:
            scale=COL_W*S/widest;f=f.font_variant(size=max(1,int(f.size*scale)));fi=fi.font_variant(size=max(1,int(fi.size*scale)))
        lh = f.size / S * 1.0
        a, dy = self.anim(t, t_in, t_out)
        if kicker: self.tracked(d, kicker.upper(), self.F["kick"], COL_X, top + dy, self.accent, a * 0.9, 5)
        y = top + (56 if kicker else 0)
        for i, ln in enumerate(lines):
            a, dy = self.anim(t, t_in, t_out, i + 1)
            if a > 0.004: self.rich(d, COL_X, y + i * lh + dy, ln, f, fi, a)
        return y + lh * len(lines)

    def body(self, d, t, t_in, t_out, text, y, k=3, f=None):
        a, dy = self.anim(t, t_in, t_out, k)
        if a > 0.004: d.text((COL_X * S, (y + dy) * S), text, font=f or self.F["body"], fill=self.sub + (int(255 * a),))

    # ---------------- voucher
    def voucher(self, base, t):
        if not (T_OFFER <= t < T_DATE + 0.4): return
        o = self.cfg["offer"]; vw, vh = (640 if self.cfg.get('safe_fit') else 700), 380
        p_in = back_out(prog(t, T_OFFER + 0.25, T_OFFER + 0.85)); p_out = e_in(prog(t, T_DATE - 0.05, T_DATE + 0.3))
        if p_in <= 0: return
        cx = (COL_X + vw/2 if self.cfg.get('safe_fit') else 860 - 60) + (1 - p_in) * -500 - p_out * 900; cy = 600
        x0, y0 = int(cx - vw / 2), int(cy - vh / 2)
        a = clamp(prog(t, T_OFFER + 0.25, T_OFFER + 0.5)) * (1 - p_out)
        card = Image.new("RGBA", (vw * S, vh * S), (0, 0, 0, 0)); d = ImageDraw.Draw(card)
        d.rounded_rectangle((0, 0, vw * S - 1, vh * S - 1), radius=30 * S, fill=self.card + (255,))
        stub = int(vw * 0.70)
        for yy in (0, vh):                            # ticket notches
            d.ellipse(((stub - 22) * S, (yy - 22) * S, (stub + 22) * S, (yy + 22) * S), fill=(0, 0, 0, 0))
        for yy in range(34, vh - 30, 22):             # perforation
            d.line((stub * S, yy * S, stub * S, (yy + 10) * S), fill=self.gold[0] + (200,), width=3 * S)
        d.rounded_rectangle((14 * S, 14 * S, (vw - 14) * S, (vh - 14) * S), radius=22 * S, outline=self.gold[0] + (150,), width=2 * S)
        # label
        lab = o.get("label", "").upper(); xx = 50 * S
        for ch in lab:
            d.text((xx, 52 * S), ch, font=self.F["vlabel"], fill=self.gold[1] + (255,)); xx += self.F["vlabel"].getlength(ch) + 5 * S
        # amount counting up
        amt = str(o.get("amount", "")); m = re.match(r"([^\d]*)([\d,\.]+)(.*)", amt)
        pc = e_out(prog(t, T_OFFER + 0.5, T_LAND), 2.4)
        if m:
            pre, val, suf = m.groups(); v = float(val.replace(",", "")); dec = len(val.split(".")[1]) if "." in val else 0
            cur = f"{v * pc:,.{dec}f}" if "," in val else f"{v * pc:.{dec}f}"
            shown = amt if pc > 0.995 else pre + cur + suf
        else: shown = amt
        fa = self.F["amount"]
        while fa.getlength(shown, **LN) > (stub - 90) * S and fa.size > 60 * S: fa = fa.font_variant(size=int(fa.size * 0.92))
        tw = int(fa.getlength(shown, **LN)) + 8; th = int(fa.size * 1.25)
        mk = Image.new("L", (tw, th), 0); ImageDraw.Draw(mk).text((0, 0), shown, font=fa, fill=255, **LN)
        gg = gradient_h(tw, th, self.gold).convert("RGBA"); gg.putalpha(mk)
        card.alpha_composite(gg, (50 * S, int(96 * S + (190 * S - fa.size) * 0.5)))
        # condition (wrapped) under the amount
        cond = o.get("condition", ""); fc = self.F["cond"]
        def wrap_condition(font):
            rows, current = [], ''
            for char in cond:
                if current and font.getlength(current+char)>(stub-90)*S:
                    split=current.rfind(' ')
                    if split>0:rows.append(current[:split]);current=current[split+1:]
                    else:rows.append(current);current=''
                current+=char
            if current:rows.append(current)
            return rows
        lines=wrap_condition(fc)
        while len(lines)*fc.size/S*1.15>92 and fc.size>12*S:
            fc=fc.font_variant(size=fc.size-2*S);lines=wrap_condition(fc)
        ca = prog(t, T_LAND + 0.1, T_LAND + 0.5)
        for i, ln in enumerate(lines):
            d.text((50 * S, (vh - 108 + i * fc.size/S*1.15) * S), ln, font=fc, fill=self.on_card + (int(230 * ca),))
        # stub text (rotated)
        st = o.get("stub", "").upper()
        if st:
            fs = self.F["vlabel"]; tw2 = int(sum(fs.getlength(ch) + 5 * S for ch in st)); lay = Image.new("RGBA", (tw2 + 10, int(fs.size * 1.4)), (0, 0, 0, 0))
            dd = ImageDraw.Draw(lay); xx = 0
            for ch in st: dd.text((xx, 0), ch, font=fs, fill=self.gold[1] + (255,)); xx += fs.getlength(ch) + 5 * S
            lay = lay.rotate(90, expand=True); card.alpha_composite(lay, (int((stub + (vw - stub) / 2) * S - lay.width / 2), int(vh * S / 2 - lay.height / 2)))
        card = card.reduce(S)
        # shine sweep on landing
        sp = prog(t, T_LAND, T_LAND + 0.55)
        if 0 < sp < 1:
            sh = Image.new("L", (vw, vh), 0); sx = int(-200 + sp * (vw + 400))
            ImageDraw.Draw(sh).polygon([(sx, 0), (sx + 90, 0), (sx - 60, vh), (sx - 150, vh)], fill=110)
            sh = sh.filter(ImageFilter.GaussianBlur(18))
            sh = Image.fromarray((np.asarray(sh, np.float32) * np.asarray(card.getchannel("A"), np.float32) / 255).astype(np.uint8))
            card.alpha_composite(Image.merge("RGBA", (Image.new("L", (vw, vh), 255),) * 3 + (sh,)))
        # shadow + paste with slight tilt that settles
        rot = (1 - p_in) * -6 + p_out * 8
        if abs(rot) > 0.05: card = card.rotate(rot, resample=Image.BICUBIC, expand=True)
        cxp, cyp = int(cx - card.width / 2), int(cy - card.height / 2)
        shd = card.getchannel("A").point(lambda v: int(v * 0.35 * a)).filter(ImageFilter.GaussianBlur(26))
        base.paste((0, 0, 0), (cxp + 10, cyp + 26), shd)
        card.putalpha(card.getchannel("A").point(lambda v: int(v * a)))
        base.paste(card, (cxp, cyp), card)

    # ---------------- chips, steps, cta
    def chip(self, base, text, x, y, a, filled=False):
        if a <= 0.004: return
        f = self.F["chip"]; tw = f.getlength(text) / S; w, h = int(tw + 64), 68
        sc = 0.85 + 0.15 * back_out(a); ww, hh = int(w * sc), int(h * sc)
        x0, y0 = int(x + (w - ww) / 2), int(y + (h - hh) / 2)
        col = self.accent if filled else (255, 255, 255)
        base.paste(col, (x0, y0), rmask(ww, hh, hh // 2).point(lambda v: int(v * clamp(a))))
        lay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0)); bb = f.getbbox(text)
        ImageDraw.Draw(lay).text(((w * S - f.getlength(text)) / 2, (h * S - (bb[1] + bb[3])) / 2), text, font=f,
                                 fill=(self.on_card if filled else self.ink) + (int(255 * clamp(a)),))
        lay = lay.reduce(S)
        if sc < 0.999: lay = lay.resize((ww, hh), Image.BICUBIC)
        base.paste(lay, (x0, y0), lay)
        return w

    def step(self, base, d, n, text, y, a, dy):
        if a <= 0.004: return 1
        r = 30; cx, cy = COL_X + r, y + 26 + dy
        lay = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        base.paste(self.accent, (int(cx - r), int(cy - r)), rmask(2 * r, 2 * r, r).point(lambda v: int(v * a)))
        f = self.F["num"]; s = str(n); bb = f.getbbox(s)
        d.text((cx * S - f.getlength(s) / 2, cy * S - (bb[1] + bb[3]) / 2), s, font=f, fill=self.on_card + (int(255 * a),))
        x = COL_X + 2 * r + 24; maxw = (COL_W + 40 - 2 * r - 24) * S
        words, on = [], False                         # (word, bold) with wrapping
        for part in ([text] if self.cfg.get('plain_copy') else text.split("*")):
            for wd in (list(part) if re.search(r'[\u3400-\u9fff]',part) else part.split()):
                words.append((wd, on))
            on = not on
        lines, cur, cw = [], [], 0
        gap='' if re.search(r'[\u3400-\u9fff]',text) else ' '
        plain,bold=self.F['step'],self.F['stepb']
        longest=max((bold.getlength(word) for word,_ in words),default=0)
        if longest>maxw:
            ratio=maxw/longest;plain=plain.font_variant(size=max(1,int(plain.size*ratio)));bold=bold.font_variant(size=max(1,int(bold.size*ratio)))
        for wd, b in words:
            ff = bold if b else plain; ww = ff.getlength(wd + gap)
            if cur and cw + ff.getlength(wd) > maxw: lines.append(cur); cur, cw = [], 0
            cur.append((wd, b)); cw += ww
        if cur: lines.append(cur)
        for li, ln in enumerate(lines):
            xx = x * S; ty = (y + 6 + li * 46 + dy) * S
            for wd, b in ln:
                ff = bold if b else plain; c = self.accent if b else self.ink
                d.text((xx, ty), wd, font=ff, fill=c + (int(255 * a),)); xx += ff.getlength(wd + gap)
        return len(lines)

    def cta(self, base, text, x, y, a, pulse):
        if a <= 0.004: return
        f = self.F["cta"]
        if f.getlength(text)>(COL_W-155)*S:f=f.font_variant(size=max(1,int(f.size*(COL_W-155)*S/f.getlength(text))))
        tw = f.getlength(text) / S; w, h = int(tw + 130), 96
        sc = (0.9 + 0.1 * back_out(a)) * (1 + 0.035 * pulse); ww, hh = int(w * sc), int(h * sc)
        x0, y0 = int(x + (w - ww) / 2), int(y + (h - hh) / 2)
        sh = rmask(ww, hh, hh // 2).filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.3 * a))
        base.paste((0, 0, 0), (x0 + 4, y0 + 14), sh)
        base.paste(self.card, (x0, y0), rmask(ww, hh, hh // 2).point(lambda v: int(v * clamp(a))))
        lay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0)); dd = ImageDraw.Draw(lay)
        # generic chat-bubble icon (not a brand logo)
        icx, icy, r = 52 * S, h * S / 2, 17 * S
        dd.ellipse((icx - r, icy - r, icx + r, icy + r), outline=self.gold[1] + (int(255 * a),), width=3 * S)
        dd.polygon([(icx - r * 0.8, icy + r * 0.5), (icx - r * 1.15, icy + r * 1.2), (icx - r * 0.2, icy + r * 0.95)], fill=self.gold[1] + (int(255 * a),))
        bb = f.getbbox(text); dd.text((88 * S, (h * S - (bb[1] + bb[3])) / 2), text, font=f, fill=self.on_card + (int(255 * a),))
        lay = lay.reduce(S)
        if abs(sc - 1) > 0.002: lay = lay.resize((ww, hh), Image.BICUBIC)
        base.paste(lay, (x0, y0), lay)

    # ---------------- frame
    def frame(self, t):
        c = self.cfg; base = self.bgimg.copy()
        self.photos(base, t)
        ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        hk, of, dt, cl = c["hook"], c["offer"], c["date"], c["claim"]
        # hook
        self.headline(d, t, 0.3, T_OFFER - 0.3, hk.get("kicker", ""), hk["headline"], 380)
        if hk.get("sub"): self.body(d, t, 0.3, T_OFFER - 0.3, hk["sub"], 680)
        # offer
        self.headline(d, t, T_OFFER + 0.1, T_DATE - 0.3, of.get("kicker", "The offer"), "", 330)
        # date
        bot = self.headline(d, t, T_DATE + 0.25, T_CLAIM - 0.3, dt.get("kicker", ""), dt["headline"], 330)
        if dt.get("sub"): self.body(d, t, T_DATE + 0.25, T_CLAIM - 0.3, dt["sub"], bot + 140, 4)
        # claim
        bot2 = self.headline(d, t, T_CLAIM + 0.25, 0, cl.get("kicker", ""), cl["headline"], 215, big=False)
        steps = cl.get("steps", [])[:3]; yy = bot2 + 50
        for i, s in enumerate(steps):
            tin = T_CLAIM + 0.75 + i * 2 * BEAT; a = e_out(prog(t, tin, tin + 0.4))
            n = self.step(base, d, i + 1, s, yy, a, (1 - a) * 24)
            yy += 46 * (n or 1) + 52
        self._cta_y = yy + 10
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S)); base = base.convert("RGB")
        protected=base.crop(PANEL) if self.cfg.get('safe_fit') else None
        self.voucher(base, t)
        if protected is not None:base.paste(protected,PANEL[:2])
        # date chips
        x = COL_X
        for i, ch in enumerate(dt.get("chips", [])[:3]):
            tin = T_DATE + 0.75 + i * BEAT; a = prog(t, tin, tin + 0.3) * (1 - e_in(prog(t, T_CLAIM - 0.3, T_CLAIM)))
            w = self.chip(base, ch, x, 600, a, filled=(i == 0)); x += (w or 200) + 18
        # cta
        if cl.get("cta"):
            tin = T_CLAIM + 0.75 + len(steps) * 2 * BEAT
            a = prog(t, tin, tin + 0.35); pulse = max(0.0, math.sin((t - tin - 0.5) * math.pi / (2 * BEAT))) if t > tin + 0.5 else 0
            self.cta(base, cl["cta"], COL_X, self._cta_y, a, pulse)
            if cl.get("fine"):
                lay = Image.new("RGBA", (W * S, 80 * S), (0, 0, 0, 0)); fa = prog(t, tin + 0.3, tin + 0.7)
                ImageDraw.Draw(lay).text((COL_X * S, 0), cl["fine"], font=self.F["cond"], fill=self.sub + (int(255 * fa),))
                lay = lay.reduce(S); base.paste(lay, (0, int(self._cta_y + 120)), lay)
        return base

# ---------------------------------------------------------------- audio
def make_audio(out_wav, n_steps=2, n_chips=2):
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; N = int((T_END + 1.5) * SR); rng = np.random.default_rng(9); ta = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, k: sosfilt(butter(2, f, k, fs=SR, output="sos"), x)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig))
        if j <= i: return
        s = sig[:j - i] * g; L[i:j] += s * (1 - max(0, pan)); R[i:j] += s * (1 + min(0, pan))
    BAR = 4 * BEAT
    chords = [[41, 57, 60, 64, 67], [40, 55, 59, 62, 67], [38, 57, 60, 65, 69], [36, 55, 59, 64, 67]]   # Fmaj9 Em7 Dm9 Cmaj7
    def keys(m, dur=0.9):                              # soft electric-piano
        t_ = np.arange(int(dur * SR)) / SR; f = mtof(m)
        s = np.sin(2*np.pi*f*t_ + 0.8*np.sin(2*np.pi*f*t_)*np.exp(-t_/0.25)) * np.exp(-t_/0.6)
        return s * np.minimum(1, t_/0.004)
    tt = np.arange(int(.35 * SR)) / SR
    kick = np.sin(2*np.pi*np.cumsum(48 + 100*np.exp(-tt/.022))/SR) * np.exp(-tt/.16)
    tc = np.arange(int(.2 * SR)) / SR
    snap = filt(rng.standard_normal(len(tc)), [1500, 6000], "band") * np.exp(-tc/.045)
    def hat(d=.04): th = np.arange(int(.1 * SR)) / SR; return filt(rng.standard_normal(len(th)), 8000, "high") * np.exp(-th / d)
    def bass(m, dur):
        t_ = np.arange(int(dur * SR)) / SR; f = mtof(m); s = filt(np.sin(2*np.pi*f*t_) + 0.25*np.sign(np.sin(2*np.pi*f*t_)), 500, "low")
        return s * np.minimum(1, t_/.005) * np.exp(-t_/0.35)
    nb = int(T_END / BEAT) + 2
    for b in range(nb):
        t0 = b * BEAT; ch = chords[int(t0 // BAR) % 4]
        if t0 >= T_END - 0.6: break
        if b >= 2: add(kick, t0, 0.45)
        if b % 2 == 1 and b >= 2: add(snap, t0, 0.16, 0.05)
        add(hat(), t0 + BEAT / 2, 0.07, -0.2)
        add(bass(ch[0] - 12, BEAT * 0.9), t0, 0.28); add(bass(ch[0] - 12, BEAT * 0.4), t0 + 0.75 * BEAT, 0.16)
        if b % 2 == 0:
            for m in ch[1:]: add(keys(m, 1.0), t0 + (0.02 if m % 2 else 0), 0.045, (-0.3, 0.3)[m % 2])
    def whoosh(d=0.5, f0=500, f1=4500):
        n = int(d * SR); x = rng.standard_normal(n); out = np.zeros(n)
        for i in range(0, n, 1200):
            fc = f0 * (f1 / f0) ** (i / n); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        return out * np.sin(np.pi * np.linspace(0, 1, n)) ** 2 / max(1e-6, np.abs(out).max())
    for ts in SCENES[1:]: add(whoosh(), ts - 0.15, 0.15)
    add(whoosh(0.6, 400, 3000), T_OFFER + 0.15, 0.12, -0.3)          # voucher slide
    for k in range(16):                                               # count ticks
        tk = T_OFFER + 0.5 + (T_LAND - T_OFFER - 0.5) * (1 - (1 - k / 16) ** (1 / 2.4))
        ti = np.arange(int(.03 * SR)) / SR; add(np.sin(2*np.pi*(2400 + 40*k)*ti)*np.exp(-ti/.006), tk, 0.06)
    th = np.arange(int(2.0 * SR)) / SR                                # landing chime
    for m, pan in ((84, -0.2), (88, 0.2), (91, 0.0)):
        add(sum(a*np.sin(2*np.pi*mtof(m)*r_*th)*np.exp(-th/d) for a, r_, d in ((1, 1, .9), (.4, 2.76, .35))), T_LAND, 0.07, pan)
    tp = np.arange(int(.08 * SR)) / SR; pop = np.sin(2*np.pi*np.cumsum(700 + 900*tp/tp[-1])/SR) * np.exp(-tp/.025)
    for i in range(n_chips): add(pop, T_DATE + 0.75 + i * BEAT, 0.15, (-0.2, 0.2)[i % 2])
    for i in range(n_steps + 1): add(pop, T_CLAIM + 0.75 + i * 2 * BEAT, 0.15, (-0.2, 0.2)[i % 2])
    th = np.arange(int(2.5 * SR)) / SR
    add(np.sin(2*np.pi*np.cumsum(45 + 55*np.exp(-th/.05))/SR) * np.exp(-th/.7), T_END - 0.6, 0.4)
    for m in (65, 69, 72, 76): add(keys(m, 2.4), T_END - 0.6, 0.06)
    fade = np.clip((T_END + 0.2 - ta) / 0.8, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = out_wav + ".raw.wav"; sf.write(raw, mix[:int(T_END * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=1.5dB,aresample=192000,alimiter=limit=0.80:attack=2:release=60:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    os.remove(raw)

def render(path):
    r = Reel(path)
    out = r.cfg.get("output", "promo_16x9.mp4"); out = out if os.path.isabs(out) else os.path.join(r.base, out)
    tmp = tempfile.mkdtemp(); vid, wav = os.path.join(tmp, "v.mp4"), os.path.join(tmp, "a.wav")
    make_audio(wav, len(r.cfg["claim"].get("steps", [])[:3]), len(r.cfg["date"].get("chips", [])[:3]))
    n = int(round(T_END * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 90 == 0: print(f"frame {i}/{n}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("wrote", out)

if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "stills":
        r = Reel(path); ts = [float(x) for x in sys.argv[3:]] or [1.8, 3.3, 4.4, 6.4, 7.3, 9.3, 11.4, 15.2]
        ims = [r.frame(x).resize((480, 270)) for x in ts]
        sh = Image.new("RGB", (480 * 4, 270 * math.ceil(len(ims) / 4)), "white")
        for k, im in enumerate(ims): sh.paste(im, ((k % 4) * 480, (k // 4) * 270))
        p = os.path.join(r.base, "stills.png"); sh.save(p); print("wrote", p)
    elif cmd == "render": render(path)
