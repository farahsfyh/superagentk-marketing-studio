#!/usr/bin/env python3
"""Countdown reel: 1-4 photos + a date in, a 15 s "opening soon / coming on" video with music out.

  python3 countdown_reel.py stills job.json [--format 9:16] [t ...]
  python3 countdown_reel.py render job.json [--format 9:16|4:5|1:1|16:9|all]

Timeline (100 BPM, beat 0.6 s)
  0.0  photo slot 1, hook title            soft piano
  3.0  arch reveal -> slot 2, reveal title whoosh
  5.4  counter: numbers roll 1 -> day       ticks, riser (background blurs in full-frame formats)
  8.4  lands on the day, month fades in     soft hit + bells, groove starts
  9.6  arch reveal -> slot 3, offer title  whoosh
 12.6  end card: photo in an arch + date + CTA   chime
 15.0  end
Photo slots by image count: 1 -> [1,1,1,1]  2 -> [1,1,2,2]  3 -> [1,2,3,3]  4 -> [1,2,3,4]
"""
import copy, io, json, math, os, subprocess, sys, tempfile
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, features

FPS, S = 30, 2
BEAT = 0.6
T2, T3, LAND, T4, T5, TEND = 3.0, 5.4, 8.4, 9.6, 12.6, 15.0
TR = 0.7
ROLL0 = 5.85
LN = {"features": ["lnum"]} if features.check("raqm") else {}
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(HERE, "fonts")
INTER = "/usr/share/fonts/opentype/inter/"

LAYOUTS = {
    "9:16": dict(size=(1080, 1920), mode="full", text=(80, 920, "center", 400), head=104, body=40, kick=27, veil=820,
                 counter=dict(cx=540, cy=1000, num=400, arch=(230, 560, 850, 1470)),
                 end=dict(arch=(200, 250, 880, 1150), layout="below", top=1215, size=100, cta=36)),
    "4:5":  dict(size=(1080, 1350), mode="full", text=(80, 920, "center", 250), head=92, body=36, kick=25, veil=620,
                 counter=dict(cx=540, cy=700, num=330, arch=(290, 250, 790, 1140)),
                 end=dict(arch=(330, 70, 750, 830), layout="below", top=880, size=88, cta=32)),
    "1:1":  dict(size=(1080, 1080), mode="full", text=(80, 920, "center", 200), head=80, body=34, kick=23, veil=520,
                 counter=dict(cx=540, cy=560, num=280, arch=(340, 190, 740, 960)),
                 end=dict(arch=(375, 60, 705, 650), layout="below", top=700, size=76, cta=30)),
    "16:9": dict(size=(1920, 1080), mode="panel", panel=(1060, 40, 1820, 1040), text=(190, 800, "left", 540), head=128, body=40, kick=26, veil=0,
                 counter=dict(cx=490, cy=520, num=380, arch=None),
                 end=dict(arch=(1060, 40, 1820, 1040), layout="left", top=300, size=124, cta=34)),
}

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a))
def e_out(p, k=3): return 1 - (1 - p) ** k
def e_in(p): return p ** 3
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def lerp(a, b, p): return a + (b - a) * p
def lerpr(r1, r2, p): return tuple(lerp(a, b, p) for a, b in zip(r1, r2))
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def roll_value(t, day):
    if day <= 1: return 1.0
    return 1 + (day - 1) * e_out(prog(t, ROLL0, LAND), 2.6)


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


class Reel:
    def __init__(self, cfg_path, fmt):
        self.base = os.path.dirname(os.path.abspath(cfg_path))
        with open(cfg_path, encoding="utf-8") as source:
            c = self.cfg = json.load(source)
        self.fmt = fmt; L = self.L = copy.deepcopy(LAYOUTS[fmt]); self.W, self.H = L["size"]; self.full = L["mode"] == "full"
        if c.get("safe_fit") and fmt == "9:16":
            L["end"].update(arch=(240, 260, 840, 1060), top=1120, size=78, cta=32)
        pth = lambda f: f if os.path.isabs(f) else os.path.join(self.base, f)
        imgs = [Image.open(pth(f)).convert("RGB") for f in c["images"][:4]]
        if not imgs: raise SystemExit("need 1-4 images")
        foc = c.get("focus") or [None] * len(imgs)
        self.focus = [tuple(f) if f else (im.width / 2, im.height * 0.52) for im, f in zip(imgs, foc + [None] * 4)]
        slots = {1: [0, 0, 0, 0], 2: [0, 0, 1, 1], 3: [0, 1, 2, 2], 4: [0, 1, 2, 3]}[len(imgs)]
        self.imgs, self.slot = imgs, slots
        self.blur = imgs[slots[1]].filter(ImageFilter.GaussianBlur(max(imgs[slots[1]].size) / 76))
        col = {k: hexrgb(v) for k, v in c.get("colors", {}).items()}
        self.bg = col.get("background", (243, 235, 223)); self.ink = col.get("ink", (46, 38, 32))
        self.accent = col.get("accent", (78, 90, 66)); self.accent_l = col.get("accent_light", (125, 138, 110))
        self.on_accent = col.get("on_accent", self.bg)
        d = c["date"]; self.day = int(d["day"]); self.month = d["month"]
        self.place = c.get("place", "").upper(); self.label = c.get("counter_label", "Opening").upper()
        self.titles = c["titles"]; self.end = c["end"]
        k = lambda px: int(px * S)
        sf = lambda name: os.path.join(FONTS, f"Cormorant-{name}.ttf")
        inter = lambda w: INTER + f"Inter-{w}.otf" if os.path.exists(INTER + f"Inter-{w}.otf") else sf("SemiBold")
        self.F = {"head": load_font(sf("SemiBold"), k(L["head"])), "head_i": load_font(sf("SemiBoldItalic"), k(L["head"])),
                  "kick": load_font(inter("SemiBold"), k(L["kick"])), "body": load_font(inter("Medium"), k(L["body"])),
                  "num": load_font(sf("Medium"), k(L["counter"]["num"])),
                  "dec": load_font(sf("MediumItalic"), k(L["counter"]["num"] * 0.26)),
                  "end": load_font(sf("SemiBold"), k(L["end"]["size"])), "end_i": load_font(sf("SemiBoldItalic"), k(L["end"]["size"])),
                  "cta": load_font(inter("SemiBold"), k(L["end"]["cta"]))}
        if c.get("font_path"):
            self.F = {name: load_font(c["font_path"], font.size) for name, font in self.F.items()}
        self.PANEL = (0, 0, self.W, self.H) if self.full else L["panel"]

    # ---------------------------------------------------------------- pictures
    def render(self, img, rect, z, focus, clear=None):
        W, H = self.W, self.H; sw, sh = img.size
        x0, y0, x1, y1 = rect; rw, rh = x1 - x0, y1 - y0
        if self.cfg.get("safe_fit"):
            # Keep the entire client photo inside the arch; do not guess face coordinates.
            x0, y0, x1, y1 = x0 + rw * .15, y0 + rw * .22, x1 - rw * .15, y1 - rh * .03
            scale = min((x1 - x0) / sw, (y1 - y0) / sh) * (.92 + .06 * clamp((z - 1) / .2))
            photo = img.resize((max(1, round(sw * scale)), max(1, round(sh * scale))), Image.Resampling.LANCZOS)
            result = Image.new("RGB", (W, H), self.bg)
            result.paste(photo, (round((x0 + x1 - photo.width) / 2), round((y0 + y1 - photo.height) / 2)))
            return result
        K0 = max(rw / sw, rh / sh); rc = ((x0 + x1) / 2, (y0 + y1) / 2)
        fx, fy = focus
        nx, ny = rc[0] + (fx - sw / 2) * K0, rc[1] + (fy - sh / 2) * K0
        # keep the focus framing from exposing an edge
        nx = min(max(nx, x1 - (sw - fx) * K0), x0 + fx * K0); ny = min(max(ny, y1 - (sh - fy) * K0), y0 + fy * K0)
        if clear:                                   # push the subject below the title block
            top_src, text_bottom, amt = clear
            head = ny + (top_src - fy) * K0 * z
            if head < text_bottom:
                ny = ny + (text_bottom - head) * amt
                ny = min(max(ny, y1 - (sh - fy) * K0 * z), y0 + fy * K0 * z)
        s = 1 / (K0 * z)
        return img.transform((W, H), Image.AFFINE, (s, 0, fx - nx * s, 0, s, fy - ny * s), resample=Image.BICUBIC, fillcolor=self.bg)

    def zoom(self, slot, t):
        sl = self.slot
        z1 = 1.04 + 0.06 * prog(t, 0, T2 + TR)
        z2s = (1.04 + 0.06 * prog(T2, 0, T2 + TR)) if sl[1] == sl[0] else 1.0
        z2 = z2s + 0.14 * prog(t, T2, T4 + TR)
        z3s = (z2s + 0.14 * prog(T4, T2, T4 + TR)) if sl[2] == sl[1] else 1.0
        z3 = z3s + 0.06 * prog(t, T4, T5)
        return (z1, z2, z3)[slot]

    def clear(self, slot, amt=1.0):
        """(subject_top, text_bottom, amount) for full-frame formats, from config "subject_top"."""
        if not self.full: return None
        i = self.slot[slot]; top = (self.cfg.get("subject_top") or [None] * 4)[i] if i < len(self.cfg.get("subject_top") or []) else None
        ti = (self.titles + [None] * 3)[slot]
        if top is None or not ti: return None
        L = self.L; n = len(ti["headline"].split("\n"))
        kick = L["kick"] * 2.1 if (slot == 0 and (ti.get("kicker") or self.place)) or ti.get("kicker") else 0
        h = kick + L["head"] * 1.02 * n + (L["body"] * 1.85 if ti.get("body") else 0)
        return (top, L["text"][3] + h / 2 + 40, amt)

    def pic(self, slot, t, rect=None, z=None, amt=1.0):
        i = self.slot[slot]
        region = rect or self.PANEL
        if self.full and rect is None and self.cfg.get("safe_fit"):
            region = {"9:16": (100, 600, 980, 1510), "4:5": (100, 450, 980, 1280), "1:1": (100, 360, 980, 1030)}[self.fmt]
        return self.render(self.imgs[i], region, z if z is not None else self.zoom(slot, t), self.focus[i], self.clear(slot, amt))

    def arch(self, rect, outline=0):
        W, H = self.W, self.H
        m = Image.new("L", (W * S, H * S), 0); d = ImageDraw.Draw(m)
        x0, y0, x1, y1 = [v * S for v in rect]; r = (x1 - x0) / 2
        if outline:
            o = outline * S
            d.arc((x0, y0, x1, y0 + 2 * r), 180, 360, fill=255, width=o)
            d.line((x0 + o / 2, y0 + r, x0 + o / 2, y1), fill=255, width=o); d.line((x1 - o / 2, y0 + r, x1 - o / 2, y1), fill=255, width=o)
        else:
            d.ellipse((x0, y0, x1, y0 + 2 * r), fill=255); d.rectangle((x0, y0 + r, x1, y1), fill=255)
        return m.reduce(S)

    def grow(self, base, p):
        x0, y0, x1, y1 = base; cx = (x0 + x1) / 2; ww = lerp(0, (x1 - x0) * 1.9 + 200, p)
        return (cx - ww / 2, y1 + 40 - ww * 1.45, cx + ww / 2, y1 + 40 + ww * 0.1)

    def soft_bg(self, t):
        b = self.render(self.blur, self.PANEL, self.zoom(1, t), self.focus[self.slot[1]], self.clear(1))
        return Image.blend(b, Image.new("RGB", (self.W, self.H), self.bg), 0.42)

    # ---------------------------------------------------------------- text
    def segs(self, line, f, fi, col, icol):
        out, on = [], False
        for part in line.split("*"):
            if part: out.append((part, fi if on else f, icol if on else col))
            on = not on
        return out

    def fit(self, lines, f, fi, maxw):
        """shrink the headline fonts if a line is wider than the text column."""
        widest = max(sum(ff.getlength(s) for s, ff, _ in self.segs(l, f, fi, 0, 0)) for l in lines)
        if widest <= maxw * S: return f, fi
        r = maxw * S / widest
        return f.font_variant(size=int(f.size * r)), fi.font_variant(size=int(fi.size * r))

    def block(self, d, t, t_in, t_out, ti):
        if not ti or t < t_in or (t_out and t > t_out + 0.35): return
        x0, tw_, align, yc = self.L["text"]
        lines = ti["headline"].split("\n"); kicker = ti.get("kicker", "").upper(); body = ti.get("body")
        f, fi = self.fit(lines, self.F["head"], self.F["head_i"], tw_)
        def anim(delay):
            p = e_out(prog(t, t_in + delay, t_in + delay + 0.5)); q = e_in(prog(t, t_out, t_out + 0.3)) if t_out else 0
            return p * (1 - q), (1 - p) * 34 - q * 26
        lh = f.size / S * 1.02; kh = self.L["kick"] * 2.1 if kicker else 0; bh = self.L["body"] * 1.85 if body else 0
        top = yc - (kh + lh * len(lines) + bh) / 2
        cx = x0 + tw_ / 2
        if kicker:
            a, dy = anim(0); self.tracked(d, kicker, self.F["kick"], top + dy, self.ink, a * 0.75, 6, None if align == "left" else cx)
        for i, ln in enumerate(lines):
            a, dy = anim(0.08 * (i + 1))
            if a <= 0.004: continue
            sg = self.segs(ln, f, fi, self.ink, self.accent)
            w = sum(ff.getlength(s) for s, ff, _ in sg); x = x0 * S if align == "left" else cx * S - w / 2
            for s, ff, c in sg:
                d.text((x, (top + kh + i * lh + dy) * S), s, font=ff, fill=c + (int(255 * a),)); x += ff.getlength(s)
        if body:
            a, dy = anim(0.9)
            if a > 0.004:
                fb = self.F["body"]; w = fb.getlength(body); x = x0 * S if align == "left" else cx * S - w / 2
                d.text((x, (top + kh + lh * len(lines) + self.L["body"] * 0.65 + dy) * S), body, font=fb, fill=self.ink + (int(235 * a),))

    def tracked(self, d, s, f, y, col, a, track, cx=None):
        if a <= 0.004 or not s: return
        tw = sum(f.getlength(c) for c in s) + track * S * (len(s) - 1)
        x = cx * S - tw / 2 if cx is not None else self.L["text"][0] * S
        for c in s:
            d.text((x, y * S), c, font=f, fill=col + (int(255 * a),)); x += f.getlength(c) + track * S

    # ---------------------------------------------------------------- counter
    def counter_layer(self, t, cx, cy, alpha):
        W, H = self.W, self.H; f = self.F["num"]; v = roll_value(t, self.day)
        n = int(math.floor(v + 1e-6)); frac = v - n; step = f.size / S * 0.78
        layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); ld = ImageDraw.Draw(layer)
        for k, off in ((n, -frac), (n + 1, 1 - frac)):
            if k > self.day or k < 1: continue
            a = clamp(1 - abs(off) * 1.15) * alpha
            if a <= 0.004: continue
            s = str(k); tw = f.getlength(s, **LN); bb = f.getbbox(s, **LN)
            ld.text((cx * S - tw / 2, cy * S + off * step * S - (bb[1] + bb[3]) / 2), s, font=f, fill=self.ink + (int(255 * a),), **LN)
        ys = np.arange(H * S, dtype=np.float32) / S
        win = np.clip((step * 0.52 - np.abs(ys - cy)) / (step * 0.2), 0, 1)[:, None]
        layer.putalpha(Image.fromarray((np.asarray(layer.getchannel("A"), np.float32) * win).astype(np.uint8)))
        bump = 1 + 0.04 * math.exp(-((t - LAND - 0.05) / 0.12) ** 2)
        if bump > 1.001:
            layer = layer.resize((int(W * S * bump), int(H * S * bump)), Image.BICUBIC)
            ox, oy = int((bump - 1) * cx * S), int((bump - 1) * cy * S)
            layer = layer.crop((ox, oy, ox + W * S, oy + H * S))
        return layer

    # ---------------------------------------------------------------- frame
    def frame(self, t):
        W, H, full, P = self.W, self.H, self.full, self.PANEL
        base = Image.new("RGB", (W, H), self.bg)
        ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        outlines = []
        C = self.L["counter"]; E = self.L["end"]
        if t < T5:
            if t < T2: pic = self.pic(0, t)
            elif t < T2 + TR and self.slot[1] != self.slot[0]:
                p = e_io(prog(t, T2, T2 + TR)); r = self.grow(P, p)
                pic = Image.composite(self.pic(1, t), self.pic(0, t), self.arch(r)); outlines.append(("cut", r, 1 - p))
            elif t < T4:
                pic = self.pic(1, t)
                if full and t >= T3:
                    pb = e_io(prog(t, T3, T3 + 0.6)) * (1 - e_io(prog(t, T4 - 0.1, T4 + 0.3)))
                    if pb > 0: pic = Image.blend(pic, self.soft_bg(t), pb)
            elif t < T4 + TR:
                p = e_io(prog(t, T4, T4 + TR))
                if full:
                    r = lerpr(C["arch"], (-W * 0.6, -H * 0.9, W * 1.6, H * 1.25), p); under = self.soft_bg(t)
                else:
                    r = self.grow(P, p); under = self.pic(1, t)
                if self.slot[2] == self.slot[1] and not full:
                    pic = self.pic(2, t)
                else:
                    pic = Image.composite(self.pic(2, t), under, self.arch(r)); outlines.append(("cut", r, 1 - p))
            else:
                pic = self.pic(2, t)
            if full: base = pic
            else: base.paste(pic, (0, 0), self.arch(P))
        else:
            p = e_io(prog(t, T5, T5 + 0.75)); zc = self.zoom(2, T5)
            if full:
                rect = lerpr((-60, -110, W + 60, H + 30), E["arch"], p); z = lerp(zc, 1.0, p) + 0.03 * prog(t, T5 + 0.75, TEND)
            else:
                rect = P; z = zc + 0.05 * prog(t, T5, TEND)
            img = self.pic(2, t, rect, z, amt=1 - p)
            if self.slot[3] != self.slot[2]:
                img4 = self.render(self.imgs[self.slot[3]], rect, 1.0 + 0.03 * prog(t, T5, TEND), self.focus[self.slot[3]])
                if full: img = Image.blend(img, img4, p)
                else:
                    pr = e_io(prog(t, T5, T5 + TR)); r = self.grow(P, pr)
                    img = Image.composite(img4, img, self.arch(r))
                    if pr < 1: outlines.append(("cut", r, 1 - pr))
            base.paste(img, (0, 0), self.arch(rect))
            if p > 0.3: outlines.append(("frame", rect, clamp((p - 0.3) / 0.5)))
        if full and t < T5 + 0.3:
            vh = self.L["veil"]; g = np.linspace(1, 0, vh) ** 1.6 * 0.5
            va = np.zeros((H, W), np.float32); va[:vh] = g[:, None]
            if t >= T5: va *= 1 - prog(t, T5, T5 + 0.3)
            base = Image.composite(Image.new("RGB", (W, H), self.bg), base, Image.fromarray((va * 255).astype(np.uint8)))
        if not full and t < 0.9:
            p = e_out(prog(t, 0.0, 0.9))
            keep = Image.new("L", (W, H), 0); ImageDraw.Draw(keep).rectangle((P[0], lerp(P[3], P[1], p), P[2], P[3]), fill=255)
            base = Image.composite(base, Image.new("RGB", (W, H), self.bg), keep)
        for kind, r, a in outlines:
            if a <= 0: continue
            if kind == "cut": m = self.arch(r, outline=3); colr = self.bg
            else:
                g = 18; m = self.arch((r[0] - g, r[1] - g, r[2] + g, r[3] + g), outline=2); colr = self.accent_l
            base = Image.composite(Image.new("RGB", (W, H), colr), base, m.point(lambda v, a=a: int(v * a)))

        if full and self.cfg.get("safe_fit") and T3 <= t < T4 + .4:
            base = Image.new("RGB", (W, H), self.bg)

        tl = self.titles + [None] * 3
        self.block(d, t, 0.25, T2 - 0.3, dict(tl[0], kicker=tl[0].get("kicker", self.place)) if tl[0] else None)
        self.block(d, t, T2 + 0.35, T3 - 0.25, tl[1])
        self.block(d, t, T4 + 0.35, T5 - 0.3, tl[2])

        counter = None
        if T3 <= t < T4 + 0.4:
            a_out = 1 - e_in(prog(t, T4 - 0.15, T4 + 0.25)); kk = C["num"] / 400
            cx, cy = C["cx"], C["cy"]
            if full and C["arch"]:
                o = e_io(prog(t, T3 + 0.2, T3 + 1.0))
                if o > 0:
                    m = np.asarray(self.arch(C["arch"], outline=3), np.float32)
                    rows = np.arange(H)[:, None] >= lerp(H, C["arch"][1] - 10, o)
                    m = Image.fromarray((m * rows * a_out).astype(np.uint8))
                    base = Image.composite(Image.new("RGB", (W, H), self.accent), base, m)
            ka = e_out(prog(t, T3 + 0.3, T3 + 0.8)) * a_out
            self.tracked(d, self.label, self.F["kick"], cy - 240 * kk, self.ink, ka * 0.8, 8, cx)
            counter = self.counter_layer(t, cx, cy, ka)
            da = e_out(prog(t, LAND + 0.05, LAND + 0.55)) * a_out
            if da > 0.004:
                f = self.F["dec"]; tw = f.getlength(self.month)
                d.text((cx * S - tw / 2, (cy + 165 * kk + (1 - da) * 24) * S), self.month, font=f, fill=self.accent + (int(255 * da),))
            sa = e_out(prog(t, LAND + 0.35, LAND + 0.85)) * a_out
            self.tracked(d, self.place, self.F["kick"], cy + 310 * kk, self.ink, sa * 0.75, 8, cx)

        if t >= T5 + 0.25: self.end_card(d, t)
        if counter is not None: ov.alpha_composite(counter)
        ovr = ov.reduce(S)
        if full and t < T5 + 0.3:
            g = ovr.getchannel("A").filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(20)).point(lambda v: min(255, int(v * 3)))
            base = Image.composite(Image.new("RGB", (W, H), self.bg), base, g.point(lambda v: int(v * 0.68)))
        base = base.convert("RGBA"); base.alpha_composite(ovr)
        return base.convert("RGB")

    def end_card(self, d, t):
        E = self.L["end"]; k = E["size"] / 100
        def anim(delay):
            p = e_out(prog(t, T5 + 0.35 + delay, T5 + 0.85 + delay)); return p, (1 - p) * 30
        lead = self.end.get("line", "Opens"); date = self.end.get("date_text") or f"{self.day} {self.month}"; cta = self.end.get("cta")
        f, fi = self.F["end"], self.F["end_i"]
        if E["layout"] == "left":
            x, top = self.L["text"][0], E["top"]
            f, fi = self.fit([lead, date], f, fi, self.L["text"][1])
            a, dy = anim(0); self.tracked(d, self.place, self.F["kick"], top + dy, self.ink, a * 0.75, 6)
            a, dy = anim(0.1)
            if a > 0.004: d.text((x * S, (top + 50 + dy) * S), lead, font=f, fill=self.ink + (int(255 * a),), **LN)
            a, dy = anim(0.18)
            if a > 0.004: d.text((x * S, (top + 50 + E["size"] * 1.07 + dy) * S), date, font=fi, fill=self.accent + (int(255 * a),), **LN)
            a, dy = anim(0.45)
            if cta: self.pill(d, x, top + 50 + E["size"] * 2.3 + dy, cta, a, left=True)
        else:
            cx, top = self.W / 2, E["top"]
            a, dy = anim(0); self.tracked(d, self.place, self.F["kick"], top + dy, self.ink, a * 0.75, 6, cx)
            a, dy = anim(0.1)
            sg = [(lead + " ", f, self.ink), (date, fi, self.accent)]
            w = sum(ff.getlength(s, **LN) for s, ff, _ in sg)
            if w > (self.W - 120) * S:
                r = (self.W - 120) * S / w; sg = [(s, ff.font_variant(size=int(ff.size * r)), c) for s, ff, c in sg]
                w = sum(ff.getlength(s, **LN) for s, ff, _ in sg)
            x = cx * S - w / 2
            if a > 0.004:
                for s, ff, c in sg:
                    d.text((x, (top + 44 * k + dy) * S), s, font=ff, fill=c + (int(255 * a),), **LN); x += ff.getlength(s, **LN)
            a, dy = anim(0.45)
            if cta: self.pill(d, cx, top + 205 * k + dy, cta, a)

    def pill(self, d, x, y, label, a, left=False):
        if a <= 0.004: return
        f = self.F["cta"]
        maxw = self.L["text"][1] - 80 if left else self.W - 180
        if f.getlength(label) > maxw * S:
            f = f.font_variant(size=max(1, round(f.size * maxw * S / f.getlength(label))))
        tw = f.getlength(label); bb = f.getbbox(label)
        px, py = 40 * S, 22 * S; w = tw + 2 * px; h = (bb[3] - bb[1]) + 2 * py
        x0 = x * S if left else x * S - w / 2; y0 = y * S
        d.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=h / 2, fill=self.accent + (int(255 * a),))
        d.text((x0 + px, y0 + py - bb[1]), label, font=f, fill=self.on_accent + (int(255 * a),))

# ---------------------------------------------------------------- audio
def make_audio(day, out_wav):
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; N = int((TEND + 0.5) * SR); rng = np.random.default_rng(11); ta = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, k: sosfilt(butter(2, f, k, fs=SR, output="sos"), x)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig)); s = sig[:j - i] * g
        L[i:j] += s * (1 - max(0, pan)); R[i:j] += s * (1 + min(0, pan))
    chords = [[41, 53, 57, 60, 64, 67], [45, 52, 55, 60, 64], [38, 53, 57, 60, 64], [46, 53, 57, 62, 65], [41, 53, 57, 60, 64, 67], [45, 52, 55, 60, 64], [41, 53, 57, 60, 64, 67]]
    BAR = 4 * BEAT; pad = np.zeros(N)
    for b in range(7):
        n = int((BAR + 1.0) * SR); tt = np.arange(n) / SR
        env = np.minimum(1, tt / 0.6) * np.exp(-np.maximum(0, tt - BAR) / 0.45); s = np.zeros(n)
        for m in chords[b]:
            for det in (-0.07, 0.07):
                f = mtof(m + det); s += np.sin(2*np.pi*f*tt) + 0.25*np.sin(4*np.pi*f*tt) + 0.08*np.sin(6*np.pi*f*tt)
        i = int(b * BAR * SR); j = min(N, i + n); pad[i:j] += (s * env)[:j - i]
    pad /= np.abs(pad).max()
    xf = np.clip((ta - LAND) / 0.5, 0, 1); duck = 1 - 0.35 * np.clip((ta - ROLL0) / 0.8, 0, 1) * (1 - xf)
    padm = (filt(pad, 900, "low") * (1 - xf) + filt(pad, 3200, "low") * xf) * duck
    L += padm * 0.22; R += padm * 0.22
    def keys(m, dur=1.4, br=1.0):
        tt = np.arange(int(dur * SR)) / SR; f = mtof(m)
        s = np.sin(2*np.pi*f*tt) + 0.4*br*np.sin(4*np.pi*f*tt)*np.exp(-tt/0.3) + 0.15*np.sin(6*np.pi*f*tt)*np.exp(-tt/0.15)
        return s * np.exp(-tt / 0.55) * np.minimum(1, tt / 0.004)
    for i, m in enumerate([72, 76, 79, 76, 81, 79, 76, 72, 74]):
        add(keys(m), 0.3 + i * BEAT, 0.10, (-0.25, 0.25)[i % 2])
    ticks, prev = [], 1
    for k in range(int((LAND - ROLL0) * 1000)):
        t = ROLL0 + k / 1000; v = int(math.floor(roll_value(t, day) + 1e-6))
        if v != prev: ticks.append(t); prev = v
    for i, t in enumerate(ticks[:-1]):
        tt = np.arange(int(0.05 * SR)) / SR
        click = filt(rng.standard_normal(len(tt)), [2500 if i % 2 else 3400, 7000], "band") * np.exp(-tt / 0.008)
        add(click + np.sin(2 * np.pi * (1900 if i % 2 else 2400) * tt) * np.exp(-tt / 0.012) * 0.4, t, 0.16, (-0.15, 0.15)[i % 2])
    def sweep(dur, f0, f1, shape):
        n = int(dur * SR); x = rng.standard_normal(n); out = np.zeros(n)
        for i in range(0, n, 1200):
            fc = f0 * (f1 / f0) ** (i / n); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        out *= shape(np.linspace(0, 1, n)); return out / np.abs(out).max()
    add(sweep(2.2, 400, 5000, lambda p: p ** 2.5), LAND - 2.2, 0.11)
    tt = np.arange(int(2.5 * SR)) / SR
    add(np.sin(2 * np.pi * np.cumsum(42 + 40 * np.exp(-tt / 0.06)) / SR) * np.exp(-tt / 0.6), LAND, 0.5)
    for m, pan in ((77, -0.2), (81, 0.2), (84, 0.0)):
        f = mtof(m); add(sum(a * np.sin(2*np.pi*f*r_*tt) * np.exp(-tt/dd) for a, r_, dd in ((1, 1, 1.2), (.4, 2.76, .5), (.18, 5.4, .25))), LAND, 0.05, pan)
    tt = np.arange(int(.4 * SR)) / SR; kick = np.sin(2*np.pi*np.cumsum(50 + 70*np.exp(-tt/.025))/SR) * np.exp(-tt/.18)
    bt, k = LAND, 0
    while bt < 14.4 - 1e-6:
        if k % 2 == 0: add(kick, bt, 0.32)
        for j, s8 in enumerate((0, 0.5)):
            th = np.arange(int(.09 * SR)) / SR
            add(filt(rng.standard_normal(len(th)), 6000, "high") * np.exp(-th / .03) * np.minimum(1, th / .01), bt + s8 * BEAT, 0.06 if s8 else 0.035, 0.3)
            ch = chords[int(bt // BAR) % 7]; add(keys(ch[[2, 3, 4, 3][(2 * k + j) % 4]] + 12, 0.8, 0.6), bt + s8 * BEAT, 0.07, (-0.35, 0.35)[j])
        bt += BEAT; k += 1
    add(sweep(0.8, 300, 2500, lambda p: np.sin(np.pi * p) ** 2), T2 - 0.1, 0.16, -0.2)
    add(sweep(0.8, 300, 2500, lambda p: np.sin(np.pi * p) ** 2), T4 - 0.1, 0.16, 0.2)
    add(sweep(0.9, 2500, 400, lambda p: np.sin(np.pi * p) ** 2), T5 - 0.05, 0.14)
    tt = np.arange(int(2.4 * SR)) / SR; f = mtof(89)
    add(sum(a*np.sin(2*np.pi*f*r_*tt)*np.exp(-tt/dd) for a, r_, dd in ((1, 1, 1.0), (.5, 2.76, .4), (.2, 5.4, .2))) * 0.08, T5 + 0.35, 1, 0.1)
    add(keys(65, 2.4) * 0.6 + keys(53, 2.4) * 0.6, 14.4, 0.12)
    fade = np.clip((TEND + 0.2 - ta) / 0.8, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = out_wav + ".raw.wav"; sf.write(raw, mix[:int(TEND * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=4.9dB,aresample=192000,alimiter=limit=0.80:attack=2:release=80:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    os.remove(raw)

# ---------------------------------------------------------------- commands
def render(cfg, fmt):
    r = Reel(cfg, fmt); W, H = r.W, r.H
    out = r.cfg.get("output", "countdown.mp4"); out = out if os.path.isabs(out) else os.path.join(r.base, out)
    stem, ext = os.path.splitext(out); out = f"{stem}_{fmt.replace(':', 'x')}_{W}x{H}{ext}"
    tmp = tempfile.mkdtemp(); vid, wav = os.path.join(tmp, "v.mp4"), os.path.join(tmp, "a.wav")
    make_audio(r.day, wav)
    n = int(round(TEND * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 90 == 0: print(f"{fmt} frame {i}/{n}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("wrote", out)

if __name__ == "__main__":
    args = sys.argv[1:]; fmt = "9:16"
    if "--format" in args:
        i = args.index("--format"); fmt = args[i + 1]; del args[i:i + 2]
    cmd, cfg = args[0], args[1]
    if cmd == "stills":
        r = Reel(cfg, fmt); ts = [float(x) for x in args[2:]] or [1.5, 3.35, 4.6, 6.6, 8.9, 9.95, 11.4, 14.5]
        tw = 480 if r.W > r.H else 300; th = int(tw * r.H / r.W)
        ims = [r.frame(x).resize((tw, th)) for x in ts]
        sh = Image.new("RGB", (tw * 4, th * math.ceil(len(ims) / 4)), "white")
        for i, im in enumerate(ims): sh.paste(im, ((i % 4) * tw, (i // 4) * th))
        p = os.path.join(r.base, f"stills_{fmt.replace(':', 'x')}.png"); sh.save(p); print("wrote", p)
    elif cmd == "render":
        for f in (LAYOUTS if fmt == "all" else [fmt]): render(cfg, f)
