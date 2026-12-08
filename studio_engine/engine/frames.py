#!/usr/bin/env python3
"""Cut a video into a JPEG frame sequence for a template, with optional crop, privacy blur boxes and freeze.
usage: frames.py in.mp4 out_dir --ss 0 --dur 4.6 [--crop x0,y0,x1,y1] [--width 1100]
                 [--blur '[[x0,y0,x1,y1,(t0,t1)],…]'] [--freeze 3.15] [--fps 30]
Blur boxes are in OUTPUT pixel coordinates (after crop/resize); t0/t1 optional (seconds into the cut).
Writes out_dir/00001.jpg … and out_dir/meta.json {n, w, h, fps}."""
import argparse, json, os, subprocess
import numpy as np, cv2

ap = argparse.ArgumentParser(); ap.add_argument("src"); ap.add_argument("out")
ap.add_argument("--ss", type=float, default=0); ap.add_argument("--dur", type=float, default=5); ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--crop"); ap.add_argument("--width", type=int, default=0); ap.add_argument("--blur", default="[]"); ap.add_argument("--freeze", type=float, default=None)
ap.add_argument("--q", type=int, default=90)
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
vf = [f"fps={a.fps}"]
if a.crop: x0, y0, x1, y1 = map(int, a.crop.split(",")); vf.insert(0, f"crop={x1 - x0}:{y1 - y0}:{x0}:{y0}")
if a.width: vf.append(f"scale={a.width}:-2:flags=lanczos")
tmp = os.path.join(a.out, "_cut.mp4")
subprocess.run([os.environ.get("FFMPEG", "ffmpeg"), "-y", "-v", "error", "-ss", str(a.ss), "-t", str(a.dur), "-i", a.src, "-vf", ",".join(vf), "-an", "-c:v", "libx264", "-crf", "12", tmp], check=True)
boxes = json.loads(a.blur)
def frost(img, b):
    x0, y0, x1, y1 = [int(v) for v in b[:4]]; h, w = img.shape[:2]; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 <= x0 or y1 <= y0: return
    r = img[y0:y1, x0:x1]; sm = cv2.resize(r, (max(1, (x1 - x0) // 14), max(1, (y1 - y0) // 14)), interpolation=cv2.INTER_AREA)
    img[y0:y1, x0:x1] = cv2.GaussianBlur(cv2.resize(sm, (x1 - x0, y1 - y0)), (0, 0), 3)
cap = cv2.VideoCapture(tmp); i = 0; last = None
while True:
    ok, f = cap.read()
    if not ok: break
    t = i / a.fps
    if a.freeze is not None and t > a.freeze and last is not None: f = last.copy()
    else:
        for b in boxes:
            if len(b) == 4 or b[4] <= t < b[5]: frost(f, b)
        last = f.copy()
    i += 1; cv2.imwrite(os.path.join(a.out, f"{i:05d}.jpg"), f, [cv2.IMWRITE_JPEG_QUALITY, a.q])
cap.release()
if last is None: raise ValueError("Source produced no frames.")
h, w = last.shape[:2]; os.remove(tmp)
json.dump({"n": i, "w": w, "h": h, "fps": a.fps}, open(os.path.join(a.out, "meta.json"), "w")); print("frames", i, w, h)
