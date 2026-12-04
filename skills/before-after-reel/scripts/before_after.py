#!/usr/bin/env python3
"""Before/after transformation reel: two aligned images in, a video with music out.

  python3 before_after.py analyze config.json [--format 16:9]   # subject box, colours, layout warnings
  python3 before_after.py stills  config.json [--format 16:9] [t ...]
  python3 before_after.py render  config.json [--format 9:16|4:5|1:1|16:9|all]

Formats: 9:16 vertical (1080x1920), 4:5 portrait (1080x1350), 1:1 square (1080x1080), 16:9 landscape (1920x1080).
Images of any aspect work: the subject is fitted into the format's subject region and the plain background
is extended past the photo edges (edge replication + soft blur + matched grain). Never use this on photos where
a person touches the image edge that would be extended.

Scenes (96 BPM grid, beat = 0.625 s):
  0.00  BEFORE hold + push-in            title 1
  2.50  light-sweep wipe -> AFTER         riser, whoosh, impact, beat drops at 3.125
  3.13  AFTER hold + callouts             title 2
  6.25  compare slider                    title 3
 10.00  split into side-by-side           title 4 (skipped if the subject is too wide)
 12.50  push to AFTER end card            title 5
 15.63  end
"""
import json, math, os, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter1d

FPS = 30
BEAT = 0.625
T_WIPE0, T_REVEAL = 2.5, 3.125
T_S4, T_S5, T_S6, T_END = 6.25, 10.0, 12.5, 15.625
S = 2                               # overlay supersampling
FD = "/usr/share/fonts/opentype/inter/"

# text: (x0, x1, kicker_y or None = vertically centred, align); region: box the subject is fitted into at zoom 1;
# panel: horizontal span used by the split and side-by-side scenes; sizes: headline px (short 1 line, 2 lines, long 1 line)
FORMATS = {
    "9:16": dict(size=(1080, 1920), text=(60, 1020, 268, "center"), region=(120, 560, 960, 1520), panel=(0, 1080), sizes=(92, 80, 66), kick=30),
    "4:5":  dict(size=(1080, 1350), text=(60, 1020, 74, "center"),  region=(140, 330, 940, 1290), panel=(0, 1080), sizes=(80, 66, 58), kick=26),
    "1:1":  dict(size=(1080, 1080), text=(60, 1020, 52, "center"),  region=(160, 270, 920, 1035), panel=(0, 1080), sizes=(72, 60, 52), kick=24),
    "16:9": dict(size=(1920, 1080), text=(110, 800, None, "left"),  region=(1110, 90, 1690, 990), panel=(880, 1920), sizes=(96, 84, 72), kick=28),
}

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)
def e_out(p): return 1 - (1 - p) ** 3
def e_in(p): return p ** 3
def e_io(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def lerp(a, b, p): return a + (b - a) * p
def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

# ---------------------------------------------------------------- background extension
def extend(img, pl, pt, pr, pb):
    """Pad an image by replicating its edge rows/columns, blurring more with distance, adding matched grain."""
    a = np.asarray(img, np.float32); h, w, _ = a.shape
    rng = np.random.default_rng(3)
    def side(strip, n, axis_len, reverse):
        # strip: (axis_len, k, 3) edge pixels -> (axis_len, n, 3) extension, n columns away from the photo
        base = strip.mean(1)                                    # (axis_len, 3)
        grain = float(np.std(strip - gaussian_filter1d(gaussian_filter1d(strip, 2, 0), 2, 1)))
        sharp = gaussian_filter1d(base, 5, 0, mode="nearest"); soft = gaussian_filter1d(base, 40, 0, mode="nearest")
        d = np.arange(1, n + 1, dtype=np.float32)[None, :, None]
        wgt = np.clip(d / 200.0, 0, 1)
        ext = sharp[:, None, :] * (1 - wgt) + soft[:, None, :] * wgt
        ext = ext + rng.normal(0, grain * 0.9, ext.shape).astype(np.float32)
        return ext[:, ::-1] if reverse else ext
    if pl or pr:
        L = side(a[:, :16], pl, h, True) if pl else np.zeros((h, 0, 3), np.float32)
        R = side(a[:, -16:], pr, h, False) if pr else np.zeros((h, 0, 3), np.float32)
        a = np.concatenate([L, a, R], 1); h, w, _ = a.shape
    if pt or pb:
        T = side(a[:16].transpose(1, 0, 2), pt, w, True).transpose(1, 0, 2) if pt else np.zeros((0, w, 3), np.float32)
        B = side(a[-16:].transpose(1, 0, 2), pb, w, False).transpose(1, 0, 2) if pb else np.zeros((0, w, 3), np.float32)
        a = np.concatenate([T, a, B], 0)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

# ---------------------------------------------------------------- reel
class Reel:
    def __init__(self, cfg_path, fmt="9:16"):
        global W, H
        self.fmt = fmt; self.L = FORMATS[fmt]; W, H = self.W, self.H = self.L["size"]
        self.base = os.path.dirname(os.path.abspath(cfg_path))
        self.cfg = c = json.load(open(cfg_path, encoding="utf-8"))
        p = lambda f: f if os.path.isabs(f) else os.path.join(self.base, f)
        before = Image.open(p(c["before"])).convert("RGB"); after = Image.open(p(c["after"])).convert("RGB")
        if before.size != after.size: after = after.resize(before.size, Image.LANCZOS)
        self.sw, self.sh = before.size
        self.raw_before, self.raw_after = before, after
        box = c.get("subject_box") or self.detect_subject(before, after)
        rx0, ry0, rx1, ry1 = self.L["region"]
        bw, bh = box[2] - box[0], box[3] - box[1]
        self.K = min((rx1 - rx0) / bw, (ry1 - ry0) / bh)
        self.sub_out = ((rx0 + rx1) / 2, (ry0 + ry1) / 2)
        # pad so every frame (zoom >= 0.98, split shifts up to half a panel) stays on image pixels
        pw = self.L["panel"][1] - self.L["panel"][0]
        need_x = (W / self.K) * 1.05 + (pw / 2) / self.K; need_y = (H / self.K) * 1.05
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        pl = int(max(0, need_x - cx) + 40); pr = int(max(0, need_x - (self.sw - cx)) + 40)
        pt = int(max(0, need_y - cy) + 40); pb = int(max(0, need_y - (self.sh - cy)) + 40)
        if c.get("background_mode") == "solid":
            pl = pt = pr = pb = 0
        self.off = (pl, pt)
        if c.get("background_mode") == "solid":
            def pad(image):
                result = Image.new("RGB", (image.width + pl + pr, image.height + pt + pb), c.get("background", "#f6f1e8"))
                result.paste(image, (pl, pt))
                return result
            self.before, self.after = pad(before), pad(after)
        else:
            self.before = extend(before, pl, pt, pr, pb); self.after = extend(after, pl, pt, pr, pb)
        self.box = [box[0] + pl, box[1] + pt, box[2] + pl, box[3] + pt]
        sp = lambda q: (q[0] + pl, q[1] + pt)
        self.focus0 = ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)
        self.focus3 = sp(c["after_focus"]) if c.get("after_focus") else self.focus0
        self.callouts = [dict(co, point=sp(co["point"])) for co in c.get("callouts", [])[:2]]
        col = {k: hexrgb(v) for k, v in c.get("colors", {}).items()}
        self.ink = col.get("ink", (42, 32, 25)); self.muted = col.get("muted", (150, 132, 114))
        self.accent = col.get("accent", (2, 68, 69)); self.accent2 = col.get("accent2", (226, 98, 10))
        self.cream = col.get("light", (248, 238, 224))
        self.wipe_slope = c.get("wipe_slope", 0.45)
        ox0, oy0 = self.nat(self.box[:2]); ox1, oy1 = self.nat(self.box[2:])
        self.sub_px = (ox0, oy0, ox1, oy1)
        self.panel = self.L["panel"]; self.pc = (self.panel[0] + self.panel[1]) / 2; self.pw = pw
        sbs = c.get("side_by_side", "auto")
        self.side_by_side = (ox1 - ox0) <= pw / 2 - 60 if sbs == "auto" else bool(sbs)
        def f(n, px):
            font = ImageFont.truetype(c.get("font_path") or FD + n, int(px * S))
            try:
                axes = font.get_variation_axes()
                font.set_variation_by_axes([800 if b"Weight" in axis["name"] and "ExtraBold" in n else
                                           600 if b"Weight" in axis["name"] else axis["default"] for axis in axes])
            except (OSError, AttributeError):
                pass
            return font
        self.load_font = f
        s1, s2, s3 = self.L["sizes"]
        self.F = {"h1": f("Inter-ExtraBold.otf", s1), "h2": f("Inter-ExtraBold.otf", s2), "h3": f("Inter-ExtraBold.otf", s3),
                  "kick": f("Inter-SemiBold.otf", self.L["kick"]), "pill": f("Inter-SemiBold.otf", 36 if W >= 1920 or H >= 1920 else 32),
                  "tag": f("Inter-Bold.otf", 28 if H >= 1350 else 24)}
        XX, YY = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        self.SS = XX + self.wipe_slope * (YY - H / 2)

    @staticmethod
    def detect_subject(a_img, b_img):
        a = np.asarray(a_img, np.int32); b = np.asarray(b_img, np.int32)
        m = np.abs(a - b).sum(2) > 40
        cols, rows = m.mean(0), m.mean(1)
        xs = np.where(cols > 0.3 * cols.max())[0]; ys = np.where(rows > 0.3 * rows.max())[0]
        if not len(xs) or not len(ys): return [0, 0, a_img.width, a_img.height]
        return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]

    def nat(self, p, dx=0.0):
        """source (padded) px -> output px at zoom 1."""
        return ((p[0] - self.focus_ref()[0]) * self.K + self.sub_out[0] + dx, (p[1] - self.focus_ref()[1]) * self.K + self.sub_out[1])

    def focus_ref(self):
        return ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)

    # ------------------------------------------------------------ camera
    def camera(self, t):
        if t < T_WIPE0: z = 1 + 0.035 * t / T_WIPE0
        elif t < T_REVEAL: z = lerp(1.035, 1.085, e_in(prog(t, T_WIPE0, T_REVEAL)))
        elif t < 3.6: z = lerp(1.085, 1.055, e_out(prog(t, T_REVEAL, 3.6)))
        elif t < T_S4: z = lerp(1.055, 1.08, e_io(prog(t, 3.6, T_S4)))
        elif t < 6.9: z = lerp(1.08, 1.0, e_io(prog(t, T_S4, 6.9)))
        else: z = lerp(1.0, 1.02, prog(t, 6.9, T_S5))
        f0, f3 = self.focus0, self.focus3
        if 3.6 <= t < T_S4: p = e_io(prog(t, 3.6, 5.2))
        elif T_S4 <= t < 6.9: p = 1 - e_io(prog(t, T_S4, 6.9))
        else: p = 0.0
        return z, (lerp(f0[0], f3[0], p), lerp(f0[1], f3[1], p))

    def layer(self, img, z, focus, dx=0.0):
        ox, oy = self.nat(focus, dx); s = 1.0 / (self.K * z)
        coeffs = (s, 0, focus[0] - ox * s, 0, s, focus[1] - oy * s)
        return img.transform((W, H), Image.AFFINE, coeffs, resample=Image.BICUBIC,
                             fillcolor=hexrgb(self.cfg.get("background", "#808080")))

    def map_pt(self, p, z, focus):
        ox, oy = self.nat(focus)
        return (ox + (p[0] - focus[0]) * self.K * z, oy + (p[1] - focus[1]) * self.K * z)

    # ------------------------------------------------------------ compositing
    def wipe(self, a_img, b_img, t):
        p = e_io(prog(t, T_WIPE0 + 0.05, T_REVEAL))
        k = self.wipe_slope; x0, y0, x1, y1 = self.sub_px
        lo, hi = -k * H / 2 - 40, W + k * H / 2 + 40
        s_lo, s_hi = x0 + k * (y1 - H / 2) - 60, x1 + k * (y0 - H / 2) + 60   # edge touches subject .. leaves it
        th = lerp(lo, s_lo, p / .2) if p < .2 else (lerp(s_lo, s_hi, (p - .2) / .6) if p < .8 else lerp(s_hi, hi, (p - .8) / .2))
        a = np.asarray(a_img, np.float32); b = np.asarray(b_img, np.float32)
        m = (1 / (1 + np.exp(np.clip(-(th - self.SS) / 14, -80, 80))))[..., None]
        out = a * (1 - m) + b * m
        if 0 < p < 1:
            out += np.exp(-((self.SS - th) / 46) ** 2)[..., None] * np.array([255, 240, 215], np.float32) * 0.55
        out *= 1 + math.exp(-((t - T_REVEAL) / 0.09) ** 2) * 0.10
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

    @staticmethod
    def split(left, right, xdiv):
        xdiv = int(round(clamp(xdiv, 0, W))); out = right.copy()
        if xdiv > 0: out.paste(left.crop((0, 0, xdiv, H)), (0, 0))
        return out

    # ------------------------------------------------------------ text
    def words(self, line, em):
        """'Easy to *spot.*' -> [(word, colour)] keeping trailing spaces."""
        emc = {"accent": self.accent, "accent2": self.accent2, "muted": self.muted, "ink": self.ink}[em]
        out, on = [], False
        for part in line.split("*"):
            for i, wd in enumerate(part.split(" ")):
                if wd: out.append([wd, emc if on else self.ink])
                if i < len(part.split(" ")) - 1 and out: out[-1][0] += " "
            on = not on
        return out

    def wrap(self, lines, f, maxw, em):
        rows = []
        for line in lines:
            cur, cw = [], 0
            for wd, col in self.words(line, em):
                ww = f.getlength(wd)
                if cur and cw + f.getlength(wd.rstrip()) > maxw:
                    rows.append(cur); cur, cw = [], 0
                cur.append((wd, col)); cw += ww
            if cur: rows.append(cur)
        for r in rows: r[-1] = (r[-1][0].rstrip(), r[-1][1])
        return rows

    def anim(self, t, t_in, t_out, delay=0.0):
        p = e_out(prog(t, t_in + delay, t_in + delay + 0.45))
        q = e_in(prog(t, t_out, t_out + 0.26)) if t_out else 0.0
        return p * (1 - q), (1 - p) * 38 - q * 30

    def draw_titles(self, d, t):
        windows = [(0.20, 2.45), (3.20, 6.12), (6.50, 9.85), (10.25, 12.38), (12.85, 0)]
        tx0, tx1, ky, align = self.L["text"]; maxw = (tx1 - tx0) * S
        for i_t, ((t_in, t_out), ti) in enumerate(zip(windows, self.cfg["titles"])):
            if not ti or t < t_in or (t_out and t > t_out + 0.3): continue
            if i_t == 3 and not self.side_by_side: continue
            lines = ti["headline"].split("\n"); plain = ti["headline"].replace("*", "")
            key = ti.get("size") or ("h1" if len(lines) == 1 and len(plain) <= 16 else ("h3" if len(lines) == 1 else "h2"))
            f = self.F[key]; em = ti.get("em", "accent2")
            rows = self.wrap(lines, f, maxw, em)
            # Fit supplied copy, including unspaced CJK, without clipping or silently dropping facts.
            while (len(rows) > 2 or any(sum(f.getlength(s) for s, _ in row) > maxw for row in rows)) and f.size > 36 * S:
                f = self.load_font("Inter-ExtraBold.otf", f.size / S - 2)
                rows = self.wrap(lines, f, maxw, em)
            a, dy = self.anim(t, t_in, t_out)
            if a <= 0: continue
            kick = ti.get("kicker", "").upper()
            gap = int(f.size / S * 1.15); kh = self.L["kick"] + 22 if kick else 0
            block = kh + gap * len(rows)
            y0 = ky if ky is not None else (H - block) / 2
            if ky is not None and not kick: y0 += 40
            cx = (tx0 + tx1) / 2
            if kick:
                self.tracked(d, kick, self.F["kick"], cx, tx0, y0 + dy, self.ink, a * 0.62, 5, align); y0 += kh
            for i, segs in enumerate(rows):
                ai, dyi = self.anim(t, t_in, t_out, 0.08 * (i + 1))
                self.segline(d, segs, f, cx, tx0, y0 + i * gap + dyi, ai, align)

    def segline(self, d, segs, f, cx, lx, y, alpha, align):
        tw = sum(f.getlength(s) for s, _ in segs)
        x = cx * S - tw / 2 if align == "center" else lx * S
        for s, col in segs:
            d.text((x, y * S), s, font=f, fill=tuple(col) + (int(255 * alpha),)); x += f.getlength(s)

    def tracked(self, d, s, f, cx, lx, y, col, alpha, track, align):
        tw = sum(f.getlength(c) for c in s) + track * S * (len(s) - 1)
        x = cx * S - tw / 2 if align == "center" else lx * S
        for c in s:
            d.text((x, y * S), c, font=f, fill=col + (int(255 * alpha),)); x += f.getlength(c) + track * S

    def pill(self, d, cx, cy, label, f, fg, bg, alpha, pad=(24, 13)):
        if alpha <= 0: return
        tw = f.getlength(label); bb = f.getbbox(label); th = bb[3] - bb[1]
        w = tw + 2 * pad[0] * S; h = th + 2 * pad[1] * S; x0, y0 = cx * S - w / 2, cy * S - h / 2
        d.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=h / 2, fill=bg + (int(240 * alpha),))
        d.text((x0 + pad[0] * S, y0 + pad[1] * S - bb[1]), label, font=f, fill=fg + (int(255 * alpha),))

    def pill_w(self, label, f): return f.getlength(label) / S + 48

    def draw_callouts(self, d, t):
        if not (4.3 <= t < T_S4 + 0.1): return
        z, focus = self.camera(t); fade = 1 - e_in(prog(t, 6.02, 6.24))
        sx0, sy0, sx1, sy1 = [v for v in self.sub_px]
        zx0 = self.map_pt(self.box[:2], z, focus)[0]; zx1 = self.map_pt(self.box[2:], z, focus)[0]
        for t_in, co in zip((4.375, 5.0), self.callouts):
            if t < t_in: continue
            px, py = self.map_pt(co["point"], z, focus)
            side = co.get("side") or ("right" if px >= (zx0 + zx1) / 2 else "left")
            pd = e_out(prog(t, t_in, t_in + 0.22)); pl = e_io(prog(t, t_in + 0.08, t_in + 0.38)); pp = e_out(prog(t, t_in + 0.25, t_in + 0.6))
            pw = self.pill_w(co["label"], self.F["pill"])
            if side == "right": lx = min(W - 30 - pw / 2, zx1 + 40 + pw / 2); end_x = lx - pw / 2
            else: lx = max(30 + pw / 2, zx0 - 40 - pw / 2); end_x = lx + pw / 2
            ly = py + co.get("label_dy", -120 * H / 1920 if H < 1920 else -120)
            pts = [(px, py), (px, ly), (end_x, ly)]
            segl = [abs(py - ly), abs(px - end_x)]; drawn = sum(segl) * pl; cur = pts[0]
            for i in range(2):
                if drawn <= 0 or segl[i] == 0: continue
                fr = min(1, drawn / segl[i]); nxt = (lerp(pts[i][0], pts[i + 1][0], fr), lerp(pts[i][1], pts[i + 1][1], fr))
                d.line((cur[0] * S, cur[1] * S, nxt[0] * S, nxt[1] * S), fill=(255, 255, 255, int(235 * fade)), width=4 * S)
                drawn -= segl[i]; cur = nxt
            r = 13 * pd
            if r > 0:
                d.ellipse(((px - r - 5) * S, (py - r - 5) * S, (px + r + 5) * S, (py + r + 5) * S), fill=(255, 255, 255, int(255 * fade)))
                d.ellipse(((px - r) * S, (py - r) * S, (px + r) * S, (py + r) * S), fill=self.accent2 + (int(255 * fade),))
            self.pill(d, lx, ly - 10 * (1 - pp), co["label"], self.F["pill"], self.cream, self.accent, pp * fade)

    def divider(self, d, x, alpha, handle=True):
        if alpha <= 0: return
        a = int(255 * alpha); sy0, sy1 = self.sub_px[1], self.sub_px[3]
        y0, y1 = (sy0 - 40, sy1 + 60) if handle else (max(0, sy0 - 130), H)
        if self.fmt == "16:9" and not handle: y0 = 0
        d.rectangle(((x - 3) * S, y0 * S, (x + 3) * S, y1 * S), fill=(255, 255, 255, a))
        if handle:
            cy, r = (sy0 + sy1) / 2, 44
            d.ellipse(((x - r) * S, (cy - r) * S, (x + r) * S, (cy + r) * S), fill=(255, 255, 255, a))
            for sg in (-1, 1):
                cx = x + sg * 14
                d.polygon([((cx + sg * 9) * S, cy * S), ((cx - sg * 5) * S, (cy - 13) * S), ((cx - sg * 5) * S, (cy + 13) * S)], fill=self.accent + (a,))

    def slider_x(self, t):
        x0, _, x1, _ = self.sub_px; c = (x0 + x1) / 2
        lo, hi = x0 + 25, x1 - 25; start = max(self.panel[0], x0 - 120)
        keys = [(6.3, start), (7.15, c), (7.55, c), (8.2, hi), (8.55, hi), (9.2, lo), (9.45, lo), (9.95, c)]
        if t <= keys[0][0]: return keys[0][1]
        for (t0, a), (t1, b) in zip(keys, keys[1:]):
            if t <= t1: return lerp(a, b, e_io(prog(t, t0, t1)))
        return c

    # ------------------------------------------------------------ frame
    def frame(self, t):
        ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        B, A = self.before, self.after
        tagB, tagA = self.cfg.get("tags", ["BEFORE", "AFTER"])
        x0, y0, x1, y1 = self.sub_px; scx = (x0 + x1) / 2
        lab_y = y0 + (y1 - y0) * 0.22
        q = self.pw / 4                                   # side-by-side shift
        if t < T_WIPE0:
            z, f = self.camera(t); base = self.layer(B, z, f)
        elif t < T_REVEAL + 0.02:
            z, f = self.camera(t); base = self.wipe(self.layer(B, z, f), self.layer(A, z, f), t)
        elif t < T_S4 + 0.05:
            z, f = self.camera(t); base = self.layer(A, z, f)
        elif t < T_S5 or (t < T_S6 and not self.side_by_side):
            z, f = self.camera(min(t, T_S5 - 0.01)); x = self.slider_x(min(t, T_S5))
            base = self.split(self.layer(B, z, f), self.layer(A, z, f), x)
            self.divider(d, x, e_out(prog(t, 6.3, 6.6)) * (1 if self.side_by_side else 1 - e_in(prog(t, 12.3, 12.5))))
            la = e_out(prog(t, 7.0, 7.4)) * (1 - e_in(prog(t, *(9.8, 10.0) if self.side_by_side else (12.3, 12.5))))
            tw = self.pill_w(tagB, self.F["tag"])
            self.pill(d, max(self.panel[0] + 20 + tw / 2, x0 - 30 - tw / 2), lab_y, tagB, self.F["tag"], self.cream, self.ink, la)
            self.pill(d, min(W - 20 - tw / 2, x1 + 30 + tw / 2), lab_y, tagA, self.F["tag"], self.cream, self.accent, la)
        elif t < T_S6:
            p = e_io(prog(t, T_S5, T_S5 + 0.6)); z = 1.02 - 0.02 * p; f = self.focus0
            sh = self.pc - scx; xd = lerp(scx, self.pc, p)
            base = self.split(self.layer(B, z, f, (sh - q) * p), self.layer(A, z, f, (sh + q) * p), xd)
            self.divider(d, xd, 1 - p, True); self.divider(d, xd, p, False)
            la = e_out(prog(t, 10.45, 10.85)) * (1 - e_in(prog(t, 12.3, 12.5)))
            ky = self.L["text"][2]
            title_bottom = (ky + 40 + self.L["sizes"][2] * 1.2) if ky is not None else -999
            ty = y0 - 58 if y0 - 58 >= max(title_bottom + 30, 50) else y1 + 48
            self.pill(d, self.pc - q, ty, tagB, self.F["tag"], self.cream, self.ink, la)
            self.pill(d, self.pc + q, ty, tagA, self.F["tag"], self.cream, self.accent, la)
        else:
            p = e_io(prog(t, T_S6, T_S6 + 0.6)); z = 1.0 + 0.04 * prog(t, T_S6, T_END); f = self.focus0
            if self.side_by_side:
                sh = self.pc - scx; x = lerp(self.pc, -10, p)
                base = self.split(self.layer(B, 1.0, f, sh - q - self.pw / 2 * p), self.layer(A, z, f, (sh + q) * (1 - p)), x)
                self.divider(d, x, 1 - p, False)
            else:
                x = lerp(scx, -10, p)
                base = self.split(self.layer(B, 1.02, f), self.layer(A, z, f), x)
                self.divider(d, x, 1 - p, True)
        self.draw_callouts(d, t); self.draw_titles(d, t)
        base = base.convert("RGBA"); base.alpha_composite(ov.reduce(S))
        return base.convert("RGB")

# ---------------------------------------------------------------- audio
def make_audio(path_wav):
    from scipy.signal import butter, sosfilt
    import soundfile as sf
    SR = 48000; DUR = T_END + 0.6; N = int(DUR * SR); rng = np.random.default_rng(7)
    ta = np.arange(N) / SR; L = np.zeros(N); R = np.zeros(N)
    filt = lambda x, f, kind: sosfilt(butter(2, f, kind, fs=SR, output="sos"), x)
    def add(sig, t0, g=1.0, pan=0.0):
        i = int(t0 * SR); j = min(N, i + len(sig)); s = sig[:j - i] * g
        L[i:j] += s * (1 - max(0, pan)); R[i:j] += s * (1 + min(0, pan))
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    chords = [[50, 57, 60, 64, 69], [53, 57, 60, 64, 67], [45, 52, 57, 60, 64], [43, 50, 55, 59, 62]] * 2
    BAR = 4 * BEAT; pad = np.zeros(N)
    for b, ch in enumerate(chords[:7]):
        n = int((BAR + 0.8) * SR); tt = np.arange(n) / SR
        env = np.minimum(1, tt / 0.45) * np.exp(-np.maximum(0, tt - BAR) / 0.35); s = np.zeros(n)
        for m in ch:
            for det in (-0.08, 0.08):
                f = mtof(m + det); s += np.sin(2*np.pi*f*tt) + .3*np.sin(4*np.pi*f*tt) + .12*np.sin(6*np.pi*f*tt)
        i = int(b * BAR * SR); j = min(N, i + n); pad[i:j] += (s * env)[:j - i]
    pad /= np.abs(pad).max(); xf = np.clip((ta - 2.9) / 0.4, 0, 1)
    padm = filt(pad, 700, "low") * 1.6 * (1 - xf) + filt(pad, 2600, "low") * xf
    L += padm * .2; R += padm * .2
    tt = np.arange(int(.45 * SR)) / SR
    kick = np.sin(2*np.pi*np.cumsum(48 + 90*np.exp(-tt/.03))/SR) * np.exp(-tt/.22)
    tt = np.arange(int(.25 * SR)) / SR
    clap = filt(rng.standard_normal(len(tt)), [900, 3200], "band") * np.exp(-tt / .07)
    bt = T_REVEAL
    while bt < T_END - 0.6:
        bi = round((bt - T_REVEAL) / BEAT)
        add(kick, bt, .55) if bi % 2 == 0 else add(clap, bt, .22, .1)
        th = np.arange(int(.08 * SR)) / SR
        add(filt(rng.standard_normal(len(th)), 7000, "high") * np.exp(-th / .018), bt + BEAT / 2, .1, -.3); bt += BEAT
    def pluck(m):
        tt = np.arange(int(.4 * SR)) / SR; f = mtof(m)
        return (np.sin(2*np.pi*f*tt) + .35*np.sin(4*np.pi*f*tt)) * np.exp(-tt/.16) * np.minimum(1, tt/.003)
    t0, k = T_REVEAL, 0
    while t0 < T_END - 0.6:
        ch = chords[int(t0 // BAR) % 7]; m = ch[[1, 2, 3, 4, 3, 2, 1, 2][k % 8]] + 12; pan = .35 if k % 2 else -.35
        add(pluck(m), t0, .13, pan); add(pluck(m), t0 + .1875, .045, -pan); t0 += BEAT / 2; k += 1
    def sweep(dur, f0, f1, shape):
        n = int(dur * SR); x = rng.standard_normal(n); out = np.zeros(n)
        for i in range(0, n, 1200):
            fc = f0 * (f1 / f0) ** (i / n); seg = x[max(0, i - 4000):i + 1200]
            out[i:i + 1200] = filt(seg, [fc * .6, min(fc * 1.6, 20000)], "band")[-len(x[i:i + 1200]):]
        out *= shape(np.linspace(0, 1, n)); return out / np.abs(out).max()
    add(sweep(1.7, 300, 6000, lambda p: p ** 2.2), T_REVEAL - 1.7, .16)
    add(sweep(.62, 400, 3500, lambda p: np.sin(np.pi * p) ** 2), 2.52, .3, -.2)
    tt = np.arange(int(1.2 * SR)) / SR
    boom = np.sin(2*np.pi*np.cumsum(40 + 50*np.exp(-tt/.05))/SR) * np.exp(-tt/.5)
    add(boom * .8 + filt(rng.standard_normal(len(tt)), 2000, "high") * np.exp(-tt/.03) * .25, T_REVEAL, .55)
    tt = np.arange(int(.09 * SR)) / SR; pop = np.sin(2*np.pi*np.cumsum(800 + 900*tt/tt[-1])/SR) * np.exp(-tt/.03)
    add(pop, 4.375, .22, .3); add(pop, 5.0, .22, -.3)
    for t0, pan in [(6.3, -.4), (7.55, .4), (8.55, -.4), (9.45, .3)]:
        add(sweep(.45, 1200, 5000, lambda p: np.sin(np.pi * p) ** 2), t0, .14, pan)
    for t0 in (10.0, 12.5): add(sweep(.6, 500, 4000, lambda p: np.sin(np.pi * p) ** 2), t0, .22)
    tt = np.arange(int(2.2 * SR)) / SR; f = mtof(88)
    add(sum(a*np.sin(2*np.pi*f*r_*tt)*np.exp(-tt/dd) for a, r_, dd in [(1, 1, .9), (.5, 2.76, .4), (.25, 5.4, .2)]) * .12, 12.8, 1, .15)
    tt = np.arange(int(1.5 * SR)) / SR; add(np.sin(2*np.pi*mtof(38)*tt) * np.exp(-tt/.6) * .3, T_END - 0.625)
    fade = np.clip((DUR - ta) / .7, 0, 1); mix = np.stack([L * fade, R * fade], 1); mix /= np.abs(mix).max() * 1.05
    raw = path_wav + ".raw.wav"; sf.write(raw, mix[:int(T_END * SR)].astype(np.float32), SR)
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", raw, "-af",
                    "volume=5.0dB,aresample=192000,alimiter=limit=0.80:attack=2:release=60:level=false,aresample=48000",
                    "-c:a", "pcm_s16le", path_wav], check=True)
    os.remove(raw)

# ---------------------------------------------------------------- commands
def analyze(r):
    x0, y0, x1, y1 = r.sub_px
    print(f"format {r.fmt} {W}x{H}   source {r.sw}x{r.sh}   scale {r.K:.3f}   padding L/T {r.off}")
    print(f"subject box (source px) {[v - o for v, o in zip(r.box, r.off * 2)]} -> output x {x0:.0f}-{x1:.0f}, y {y0:.0f}-{y1:.0f}")
    print(f"side_by_side: {r.side_by_side}")
    warn = []
    a = np.asarray(r.raw_before, np.int32); b = np.asarray(r.raw_after, np.int32)
    bg = np.abs(a - b).sum(2)[: r.sh // 8].mean()
    if bg > 25: warn.append(f"backgrounds differ (mean diff {bg:.0f}). Wipe and slider assume the same shot - align the images first.")
    if r.K > 1.6: warn.append(f"photo is upscaled {r.K:.2f}x - use a larger source image if you have one.")
    if r.off[0] > 40 or r.off[1] > 40:
        warn.append("background is extended past the photo edges - check the stills sheet; only OK for plain studio/wall backgrounds.")
    sub = r.raw_after.crop([v - o for v, o in zip(r.box, r.off * 2)]).quantize(8).convert("RGB")
    print("after-image colours (count, hex, saturation):")
    for n, c in sorted(sub.getcolors(1 << 20), reverse=True)[:8]:
        mx, mn = max(c), min(c); print(f"  {n:7d}  #{c[0]:02x}{c[1]:02x}{c[2]:02x}  sat {0 if mx == 0 else (mx - mn) / mx:.2f}")
    print("WARNINGS:" if warn else "no layout warnings"); [print("  -", w) for w in warn]

def render(cfg_path, fmt):
    r = Reel(cfg_path, fmt)
    out = r.cfg.get("output", "before_after.mp4")
    out = out if os.path.isabs(out) else os.path.join(r.base, out)
    stem, ext = os.path.splitext(out); out = f"{stem}_{fmt.replace(':', 'x')}_{W}x{H}{ext}"
    tmp = tempfile.mkdtemp(); vid = os.path.join(tmp, "v.mp4"); wav = os.path.join(tmp, "a.wav")
    make_audio(wav)
    n = int(round(T_END * FPS))
    ff = subprocess.Popen([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(r.frame(i / FPS).tobytes())
        if i % 90 == 0: print(f"{fmt} frame {i}/{n}", flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run([os.getenv("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out], check=True)
    print("wrote", out)

if __name__ == "__main__":
    args = sys.argv[1:]; fmt = "9:16"
    if "--format" in args:
        i = args.index("--format"); fmt = args[i + 1]; del args[i:i + 2]
    cmd, cfg = args[0], args[1]
    if cmd == "analyze": analyze(Reel(cfg, fmt))
    elif cmd == "stills":
        r = Reel(cfg, fmt)
        ts = [float(x) for x in args[2:]] or [1.2, 2.85, 4.0, 5.8, 7.3, 8.4, 10.8, 13.8]
        tw = 480 if W > H else 360; th = int(tw * H / W)
        ims = [r.frame(t).resize((tw, th)) for t in ts]
        sheet = Image.new("RGB", (tw * 4, th * math.ceil(len(ims) / 4)), "white")
        for i, im in enumerate(ims): sheet.paste(im, ((i % 4) * tw, (i // 4) * th))
        p = os.path.join(r.base, f"stills_{fmt.replace(':', 'x')}.png"); sheet.save(p); print("wrote", p)
    elif cmd == "render":
        for f in (FORMATS if fmt == "all" else [fmt]): render(cfg, f)
