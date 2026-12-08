#!/usr/bin/env python3
"""Chip-driven music bed, arranged to the video's own markers.
usage: music.py spec.json out.wav
spec: {mood: house|quirky|lofi, bpm, beats, drops:[beat..], breaks:[[a,b]..], end: beat, tail: sec, intro: beats}
- house  : progressive house (pace upbeat/hype, tone bold/dramatic)
- quirky : bouncy marimba + pizzicato + snaps (tone funny, cartoon styles)
- lofi   : swung dusty drums, rhodes, vinyl (pace chill, heartwarming)
Original synthesis, no samples, deterministic."""
import json, sys
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve

SR = 44100
rng = np.random.default_rng(7)
def hz(m): return 440.0 * 2 ** ((m - 69) / 12)
def lp(x, f, o=2): return sosfilt(butter(o, min(f, SR / 2 - 100), "low", fs=SR, output="sos"), x)
def hp(x, f, o=2): return sosfilt(butter(o, f, "high", fs=SR, output="sos"), x)
def bp(x, a, b, o=2): return sosfilt(butter(o, [a, min(b, SR / 2 - 200)], "band", fs=SR, output="sos"), x)
def tt(d): return np.arange(max(1, int(d * SR))) / SR
def saw(f, t, ph=0.0): x = (f * t + ph) % 1.0; return 2 * x - 1
def env(n, a=.003, r=.03):
    e = np.ones(n); a = min(n, int(a * SR)); r = min(n, int(r * SR))
    if a: e[:a] = np.linspace(0, 1, a)
    if r: e[-r:] *= np.linspace(1, 0, r)
    return e

# ------------------------------------------------------------------ instruments
def kick(soft=False):
    t = tt(.45); f = 48 + (80 if soft else 110) * np.exp(-t * 32); ph = 2 * np.pi * np.cumsum(f) / SR
    k = np.sin(ph) * np.exp(-t * (9 if soft else 7.5)); k[:int(.004 * SR)] += rng.normal(0, .4, int(.004 * SR))
    return np.tanh(k * 1.6) * (.7 if soft else .95)
def clap(snap=False):
    t = tt(.25 if snap else .32); n = rng.normal(0, 1, len(t)); e = np.zeros(len(t))
    for d in ((0,) if snap else (0, .011, .022)): e += np.exp(-np.clip(t - d, 0, None) * (110 if snap else 60)) * (t >= d)
    if not snap: e += .5 * np.exp(-t * 12)
    return bp(n * e, 1500 if snap else 900, 7000 if snap else 5000) * (.8 if snap else .9)
def snare_lofi():
    t = tt(.3); n = lp(rng.normal(0, 1, len(t)), 5000) * np.exp(-t * 18); b = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25)
    return (n * .6 + b * .5) * .7
def hat(open_=False, dull=False):
    t = tt(.28 if open_ else .06); n = rng.normal(0, 1, len(t))
    s = hp(n, 7000 if not dull else 5000, 4) * np.exp(-t * (14 if open_ else 70))
    return (lp(s, 9000) if dull else s) * (.3 if open_ else .24)
def crash():
    t = tt(2.2); return hp(rng.normal(0, 1, len(t)), 4500) * np.exp(-t * 2.2) * .35
def impact():
    t = tt(1.6); f = 40 + 70 * np.exp(-t * 10); ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t * 2.8); n = lp(rng.normal(0, 1, len(t)), 1800) * np.exp(-t * 6) * .6
    return np.tanh((s + n) * 1.4) * .9
def riser(d):
    t = tt(d); n = rng.normal(0, 1, len(t)); out = np.zeros(len(t)); seg = int(.05 * SR)
    for i in range(0, len(t), seg):
        f = 400 + 7000 * (i / len(t)) ** 2
        out[i:i + seg] = bp(n[i:i + seg + 2000], f * .6, min(f * 1.6, 18000))[:len(out[i:i + seg])]
    sw = np.sin(2 * np.pi * np.cumsum(200 + 1400 * (t / d) ** 2) / SR) * .12
    return (out * .5 + sw) * (t / d) ** 2
def supersaw(m, d, cut=5000, voices=7, det=.18):
    t = tt(d); f0 = hz(m); s = np.zeros(len(t))
    for v in range(voices):
        c = (v - (voices - 1) / 2) / ((voices - 1) / 2) * det; s += saw(f0 * 2 ** (c / 12), t, rng.random())
    return lp(s / voices, cut)
def pluck(m, d, bright=4500):
    t = tt(d); f = hz(m)
    s = .6 * saw(f, t) + .28 * np.sign(np.sin(2 * np.pi * f * t)) + .25 * saw(f * 2.003, t)
    return lp(s, bright) * (np.exp(-t * 5.5) * .85 + .15 * np.exp(-t * 1.2)) * env(len(t))
def bass(m, d, cut=900):
    t = tt(d); f = hz(m)
    s = .7 * saw(f, t) + .5 * np.sin(2 * np.pi * f * t) + .3 * saw(f * 1.005, t)
    return lp(s, cut) * env(len(t), .004, .04)
def marimba(m, d):
    t = tt(d); f = hz(m)
    s = np.sin(2 * np.pi * f * t) * np.exp(-t * 7) + .35 * np.sin(2 * np.pi * f * 4 * t) * np.exp(-t * 22) + .12 * np.sin(2 * np.pi * f * 10 * t) * np.exp(-t * 40)
    return s * env(len(t), .001, .02) * .8
def glock(m, d):
    t = tt(d); f = hz(m)
    s = np.sin(2 * np.pi * f * t) * np.exp(-t * 3) + .4 * np.sin(2 * np.pi * f * 2.76 * t) * np.exp(-t * 6) + .2 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t * 10)
    return s * env(len(t), .001, .05) * .45
def pizz(m, d):
    t = tt(d); f = hz(m)
    s = sum(np.sin(2 * np.pi * f * k * t) / k ** 1.3 for k in range(1, 7)) * np.exp(-t * 9)
    return lp(s, 2500) * env(len(t), .002, .02) * .8
def rhodes(m, d):
    t = tt(d); f = hz(m)
    s = np.sin(2 * np.pi * f * t + .8 * np.sin(2 * np.pi * f * t) * np.exp(-t * 3)) * np.exp(-t * 1.1)
    s *= 1 + .15 * np.sin(2 * np.pi * 4.5 * t)
    return s * env(len(t), .004, .15) * .35
def subbass(m, d):
    t = tt(d); f = hz(m); return np.sin(2 * np.pi * f * t) * env(len(t), .01, .08) * .9
def piano(m, d):
    t = tt(d); f = hz(m)
    s = sum(np.sin(2 * np.pi * f * k * t) * a * np.exp(-t * (2.4 + k)) for k, a in ((1, 1), (2, .45), (3, .22), (4, .12)))
    return s * env(len(t), .002, .2) * .5

# ------------------------------------------------------------------ render
def render(spec):
    mood = spec.get("mood", "house"); bpm = spec["bpm"]; B = 60 / bpm; NB = int(spec["beats"])
    drops = sorted(set(int(round(d)) for d in spec.get("drops", []))); breaks = [[int(round(a)), int(round(c))] for a, c in spec.get("breaks", [])]; endb = int(round(spec.get("end", NB)))
    NB = max(NB, endb)
    intro = spec.get("intro", 4); tail = spec.get("tail", 2.5)
    N = int((NB * B + tail) * SR)
    bus = {k: [np.zeros(N), np.zeros(N)] for k in ("drums", "bass", "pad", "lead", "arp", "fx", "keys")}
    def put(name, sig, t0, pan=0.0, g=1.0):
        i = int(t0 * SR)
        if i >= N or i < 0: return
        j = min(N, i + len(sig)); s = sig[:j - i] * g
        bus[name][0][i:j] += s * (1 - max(0, pan)); bus[name][1][i:j] += s * (1 + min(0, pan))
    inbreak = lambda b: any(a <= b < c for a, c in breaks)
    kicks = []
    if mood == "house":
        PROG = [(57, [0, 3, 7]), (53, [0, 4, 7]), (48, [0, 4, 7]), (55, [0, 4, 7])]
        HOOK = [[(0, .5, 76), (.5, .5, 76), (1, .5, 74), (1.5, 1, 72), (2.5, .5, 74), (3, 1, 76)],
                [(0, .5, 77), (.5, .5, 76), (1, .5, 74), (1.5, 1, 72), (2.5, .5, 69), (3, 1, 72)],
                [(0, .5, 79), (.5, .5, 79), (1, .5, 76), (1.5, 1, 72), (2.5, .5, 74), (3, 1, 76)],
                [(0, .75, 74), (.75, .75, 74), (1.5, .5, 71), (2, .5, 74), (2.5, .5, 79), (3, 1, 79)]]
        K, C, HC, HO = kick(), clap(), hat(), hat(True)
        for b in range(endb):
            t0 = b * B; root, iv = PROG[(b // 4) % 4]; br = inbreak(b); ins = b < intro
            if not br and not ins:
                put("drums", K, t0); kicks.append(t0)
                if b % 2: put("drums", C, t0, 0, .8)
                put("drums", HO, t0 + B / 2, .15, .9)
                for k in (0, 1, 3): put("drums", HC, t0 + k * B / 4, -.2, .7 if k else .5)
                bm = root - 24 if root > 52 else root - 12
                put("bass", bass(bm, B * .45), t0 + B / 2, 0, .55); put("bass", bass(bm + 12, B * .2), t0 + B * .75, 0, .25)
            notes = [root + 12 + iv[k % 3] + (12 if k % 4 == 3 else 0) for k in range(4)]
            for k in range(4): put("arp", pluck(notes[(b * 4 + k) % 4], B / 4 * .9, 2600 if ins else 3800), t0 + k * B / 4, .35 if k % 2 else -.35, .15)
            if br:
                for k, n in enumerate([root + 12 + x for x in iv]): put("keys", piano(n, B * 1.8), t0 + (k % 2) * B / 2, (-.3, .3)[k % 2], .33)
        for bar in range(0, endb, 4):
            root, iv = PROG[(bar // 4) % 4]; d = 4 * B + .05
            cut = 900 if bar < intro else (2200 if inbreak(bar) else 4300)
            for k, x in enumerate(iv + [12]): put("pad", supersaw(root + x, d, cut), bar * B, (-.5, .5, -.2, .2)[k], .14)
        for b in range(intro, endb, 4):
            if inbreak(b): continue
            for off, ln, m in HOOK[(b // 4) % 4]:
                if b + off >= endb: continue
                put("lead", pluck(m, ln * B * .95, 5200) + supersaw(m, ln * B * .95, 3500, 5, .12) * .4, (b + off) * B, 0, .3)
        if intro >= 2: put("fx", riser(min(intro, 4) * B), (intro - min(intro, 4)) * B, 0, .6)
        for a, c in breaks: put("fx", riser(min(4, c - a) * B), (c - min(4, c - a)) * B, 0, .7)
    elif mood == "quirky":
        PROG = [(60, [0, 4, 7]), (57, [0, 3, 7]), (53, [0, 4, 7]), (55, [0, 4, 7])]   # C Am F G
        MEL = [[(0, .5, 79), (.5, .5, 76), (1, .5, 72), (1.5, .5, 76), (2, 1, 79), (3, .5, 81), (3.5, .5, 79)],
               [(0, .5, 76), (.5, .5, 72), (1, 1, 69), (2, .5, 72), (2.5, .5, 76), (3, 1, 74)],
               [(0, .5, 77), (.5, .5, 81), (1, .5, 84), (1.5, .5, 81), (2, 1, 77), (3, .5, 76), (3.5, .5, 74)],
               [(0, .5, 79), (.5, .5, 74), (1, .5, 71), (1.5, .5, 74), (2, 1.5, 79), (3.5, .5, 67)]]
        K, SN, HC = kick(True), clap(True), hat(False, True)
        for b in range(endb):
            t0 = b * B; root, iv = PROG[(b // 4) % 4]; br = inbreak(b); ins = b < intro
            bn = root - 24 + (0 if b % 2 == 0 else 7)
            put("bass", pizz(bn, B * .9), t0, 0, .7 if not ins else .45)
            if not br:
                if not ins: put("drums", K, t0, 0, .7); kicks.append(t0)
                if b % 2: put("drums", SN, t0, .1, .75)
                for k in (1, 3): put("drums", HC, t0 + k * B / 4, -.2, .5)
            # off-beat marimba chords
            for k, x in enumerate(iv): put("keys", marimba(root + 12 + x, B * .45), t0 + B / 2, (-.3, 0, .3)[k], .22)
        for b in range(intro, endb, 4):
            if inbreak(b): continue
            for off, ln, m in MEL[(b // 4) % 4]:
                if b + off >= endb: continue
                put("lead", glock(m, ln * B * 1.6), (b + off) * B, .1, .5); put("lead", marimba(m - 12, ln * B), (b + off) * B, -.1, .25)
    else:  # lofi
        PROG = [(53, [0, 4, 7, 11]), (52, [0, 3, 7, 10]), (50, [0, 3, 7, 10]), (48, [0, 4, 7, 11])]   # Fmaj7 Em7 Dm7 Cmaj7
        MEL = [[(0, 1.5, 76), (2, .5, 74), (2.5, 1.5, 72)], [(0, 1, 71), (1, 1, 74), (2.5, 1.5, 76)],
               [(0, 1.5, 77), (2, 1, 76), (3, 1, 74)], [(0, 2, 72), (2.5, .5, 71), (3, 1, 67)]]
        K, SN, HC = kick(True), snare_lofi(), hat(False, True)
        sw = B * .09   # swing
        for b in range(endb):
            t0 = b * B; root, iv = PROG[(b // 4) % 4]; br = inbreak(b); ins = b < intro
            if not br and not ins:
                if b % 4 in (0, 2) or (b % 4 == 3 and b % 8 == 7): put("drums", K, t0 + (B / 2 + sw if b % 4 == 3 else 0), 0, .85); kicks.append(t0)
                if b % 2: put("drums", SN, t0, .05, .8)
                for k in (0, 1): put("drums", HC, t0 + k * B / 2 + (sw if k else 0), -.2, .55 if k else .4)
            if b % 4 == 0 and not ins: put("bass", subbass(root - 12, B * 3.5), t0, 0, .6)
        for bar in range(0, endb, 4):
            root, iv = PROG[(bar // 4) % 4]
            for k, x in enumerate(iv): put("keys", rhodes(root + x, B * 3.9), bar * B + k * .018, (-.3, .3, -.15, .15)[k], .55)
        for b in range(intro, endb, 4):
            if inbreak(b): continue
            for off, ln, m in MEL[(b // 4) % 4]:
                if b + off < endb: put("lead", rhodes(m, ln * B * 1.1) * 1.3, (b + off) * B, .1, .5)
        crackle = (rng.random(N) > .9993) * rng.normal(0, .5, N); hiss = lp(rng.normal(0, .012, N), 6000)
        for ch in (0, 1): bus["fx"][ch] += lp(crackle, 5000) * .4 + hiss
    # accents: crash + impact on drops; end hit
    for d in drops:
        if d < endb:
            put("fx", crash(), d * B, 0, .55 if mood != "lofi" else .2)
            if mood == "house": put("fx", impact(), d * B, 0, .5)
    root = {"house": 57, "quirky": 60, "lofi": 53}[mood]
    if mood == "house":
        put("fx", impact(), endb * B, 0, .9); put("fx", crash(), endb * B, 0, .8)
        for k, x in enumerate([0, 3, 7, 12]): put("pad", supersaw(root + x, 3.0, 3000) * np.exp(-tt(3.0) * 1.2), endb * B, (-.4, .4, -.2, .2)[k], .2)
    elif mood == "quirky":
        for k, m in enumerate([72, 76, 79, 84]): put("lead", glock(m, 2.0), endb * B + k * .07, 0, .5)
        put("bass", pizz(36, 1.0), endb * B, 0, .8)
    else:
        for k, x in enumerate([0, 4, 7, 11, 14]): put("keys", rhodes(root + x, 3.0), endb * B + k * .05, 0, .5)
    # sidechain + space
    sc = np.ones(N)
    for k in kicks:
        i = int(k * SR); n = min(N - i, int(B * SR)); x = np.arange(n) / SR
        sc[i:i + n] = np.minimum(sc[i:i + n], 1 - (.65 if mood == "house" else .3) * np.exp(-x / .09))
    def reverb(x, dur=2.2, wet=.25):
        t = tt(dur); ir = rng.normal(0, 1, len(t)) * np.exp(-t * 3.2); ir = lp(ir, 6000); ir /= np.sqrt(np.sum(ir ** 2))
        return x + fftconvolve(x, ir)[:len(x)] * wet
    def delay(x, d, fb=.35, mix=.3):
        y = x.copy(); n = int(d * SR)
        for k in range(1, 4): y[n * k:] += x[:-n * k] * (fb ** k) * mix / fb
        return y
    for ch in (0, 1):
        for k in ("pad", "bass", "arp", "keys"): bus[k][ch] *= sc
        bus["lead"][ch] = reverb(delay(bus["lead"][ch], B * (.75 if ch else .5)), 2.0, .2)
        bus["pad"][ch] = reverb(bus["pad"][ch], 2.6, .3); bus["arp"][ch] = reverb(bus["arp"][ch], 1.6, .18)
        bus["keys"][ch] = reverb(bus["keys"][ch], 2.4, .3 if mood != "quirky" else .15)
    Lm = sum(bus[k][0] for k in bus); Rm = sum(bus[k][1] for k in bus)
    mix = np.stack([Lm, Rm], 1); mix = hp(mix.T, 28).T
    if mood == "lofi": mix = lp(mix.T, 7500).T
    mix = np.tanh(mix / (np.percentile(np.abs(mix), 99.9) + 1e-9) * 1.1) * .9
    fo = int(1.0 * SR); mix[-fo:] *= np.linspace(1, 0, fo)[:, None]
    return mix

if __name__ == "__main__":
    spec = json.load(open(sys.argv[1])); sf.write(sys.argv[2], render(spec), SR); print("music", spec.get("mood"), spec["bpm"])
