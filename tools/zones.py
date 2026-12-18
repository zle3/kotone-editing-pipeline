"""Screen zones: everything has its own space on screen, and nothing covers the face.

Finds the speaker's face in a project's talking clips (OpenCV, a few frames per clip, cached), then lays out four
zones in the 1080x1920 frame, all inside the 3:4 grid-safe area (12.5%-87.5% of height). Captions also stay above 80%,
where the platforms draw the username, description and audio line:

  title    above the head: title box and DAY label
  face     no-go: eyes and mouth (nothing goes here unless the element sets "overlap": true)
  captions on the chest, just under the chin
  popups   below the captions: proof screenshots and pop-ups

Usage:
  python tools/zones.py projects/<video>/edit.json            # print zones + suggested spec values
  python tools/zones.py projects/<video>/edit.json --apply    # also write caption_margin_v and "zones" into the spec
assemble.py runs it with --apply after every edit it builds.
Writes <work_dir>/zones.png: a small frame with the zones drawn (green face band, dashed title and pop-up boxes,
yellow caption band), the same check as the reference reel. render.py reads "zones" from the spec and reports any
title, caption, end card or pop-up that covers the face.
"""
import json
import os
import subprocess
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H = 1080, 1920
SAFE_TOP, SAFE_BOT = 0.125 * H, 0.875 * H
UI_BOT = 0.80 * H  # below this, Reels/TikTok/Shorts draw the username, description and audio line over the video
# Caption/framing guide (docs/editor-bible.md, "Captions and framing"): eye line about a third down (32-37%),
# captions on the chest around 51-58%, pictures above the head or on the chest, nothing at the edges, nothing in the
# right-hand button column (x > 86%) from 47% down, nothing below 83% (the editor keeps captions above 80%).
EYE_LINE = (0.32 * H, 0.37 * H)
CAP_TOP = 0.51 * H
SIDE = (0.14 * W, 0.86 * W)


def frame_at(path, t):
    """One frame at t seconds, scaled and cropped to 1080x1920 the way render.py fills the frame."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
                          f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", "-f", "rawvideo",
                          "-pix_fmt", "bgr24", "-"], capture_output=True)
    if len(out.stdout) != W * H * 3:
        return None
    return np.frombuffer(out.stdout, np.uint8).reshape(H, W, 3)


def faces_in(img):
    cas = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    small = cv2.resize(img, (W // 3, H // 3))
    gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    found = cas.detectMultiScale(gray, 1.1, 6, minSize=(60, 60))
    return [(x * 3, y * 3, w * 3, h * 3) for x, y, w, h in found]


def detect(spec, work):
    """Median face box over a few frames of each talking clip. Cached in work/zones_face.json."""
    cache = os.path.join(work, "zones_face.json")
    files = sorted({c["file"] for c in spec.get("clips", []) if c.get("mode", "talk") == "talk"})
    if os.path.exists(cache):
        c = json.load(open(cache))
        if c.get("files") == files:
            return c["face"], c.get("frame_t")
    src = os.path.expandvars(spec["source_dir"])
    boxes, first = [], None
    for f in files:
        clips = [c for c in spec["clips"] if c["file"] == f]
        times = []
        for c in clips:
            a, b = c.get("trim", [0, 10])
            times += [a + (b - a) * k / 4 for k in (1, 2, 3)]
        for t in times[:9]:
            img = frame_at(os.path.join(src, f), t)
            if img is None:
                continue
            fs = faces_in(img)
            if fs:
                boxes.append(max(fs, key=lambda b: b[2] * b[3]))
                first = first or (f, t)
    if not boxes:
        raise SystemExit("No face found in the talking clips. Set \"zones\" in the spec by hand.")
    face = [int(np.median([b[i] for b in boxes])) for i in range(4)]
    json.dump({"files": files, "face": face, "frame_t": first, "samples": len(boxes)}, open(cache, "w"))
    return face, first


def layout(face):
    """Zones as pixel boxes [x0, y0, x1, y1] from a face box (x, y, w, h)."""
    x, y, w, h = face
    head_top = max(SAFE_TOP, y - 0.45 * h)                # hair and cap sit above the detected face
    chin = y + h * 0.98
    cap_h = 0.045 * H                                     # one line: phrase captions are 2-3 words
    cap_top = max(CAP_TOP, chin + 0.01 * H)                   # on the chest: under the chin, never higher than 51%
    cap_bot = min(SAFE_BOT, UI_BOT, cap_top + cap_h)          # and above the platform UI
    z = {
        "face": [x - 0.1 * w, y + 0.2 * h, x + w * 1.1, chin],  # eyes to chin: never covered
        "title": [0.08 * W, SAFE_TOP, 0.92 * W, max(SAFE_TOP + 0.06 * H, head_top)],
        "captions": [SIDE[0], max(chin, cap_bot - cap_h), SIDE[1], cap_bot],
    }
    if cap_bot - chin < 0.03 * H:
        z["note_captions"] = "chin is low in frame: no room for captions above the platform UI; raise the phone or sit back"
    eye = y + 0.4 * h
    if not EYE_LINE[0] <= eye <= EYE_LINE[1]:
        z["note_framing"] = (f"eye line at {eye / H:.0%} of the height; the guide puts it at 32-37%: "
                             + ("sit back or raise the phone" if eye > EYE_LINE[1] else "lower the phone or move closer"))
    z["popups"] = [SIDE[0], z["captions"][3] + 0.01 * H, SIDE[1], 0.77 * H]  # chest, clear of the buttons and description
    if z["popups"][3] - z["popups"][1] < 0.12 * H:
        # Close framing: no room under the captions, so pop-ups take the space above the eyes (shared with the
        # title box over time; render.py's overlap check catches a clash).
        z["popups"] = [SIDE[0], SAFE_TOP, SIDE[1], z["face"][1] - 0.01 * H]
        z["note"] = "close framing: pop-ups go above the eyes; sit back about a foot for room under the captions"
    return {k: ([round(v) for v in b] if isinstance(b, list) else b) for k, b in z.items()}


def draw(img, z, path):
    out = img.copy()
    over = out.copy()
    fx0, fy0, fx1, fy1 = z["face"]
    eye0, eye1 = int(fy0 + (fy1 - fy0) * 0.15), int(fy0 + (fy1 - fy0) * 0.45)
    cv2.rectangle(over, (int(0.13 * W), eye0), (int(0.87 * W), eye1), (60, 200, 60), -1)   # eye band
    c = z["captions"]
    cv2.rectangle(over, (c[0], c[1]), (c[2], c[3]), (60, 170, 200), -1)                     # caption band
    out = cv2.addWeighted(over, 0.45, out, 0.55, 0)

    def dashed(b, color):
        x0, y0, x1, y1 = b
        for a, bb, fixed, horiz in ((x0, x1, y0, True), (x0, x1, y1, True), (y0, y1, x0, False), (y0, y1, x1, False)):
            for s in range(int(a), int(bb), 40):
                e = min(s + 24, int(bb))
                p, q = ((s, fixed), (e, fixed)) if horiz else ((fixed, s), (fixed, e))
                cv2.line(out, p, q, color, 6)
    dashed(z["title"], (60, 230, 60))
    dashed(z["popups"], (60, 230, 60))
    cv2.rectangle(out, (fx0, fy0), (fx1, fy1), (80, 80, 255), 3)                            # face: no-go
    for name in ("title", "captions", "popups"):
        b = z[name]
        ty = b[3] - 16 if name == "popups" else b[1] + 44  # pop-ups may share the top with the title
        cv2.putText(out, name, (b[0] + 12, ty), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (255, 255, 255), 3)
    cv2.putText(out, "face: keep clear", (fx0, fy0 - 14), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (80, 80, 255), 3)
    for yy in (SAFE_TOP, SAFE_BOT):
        cv2.line(out, (0, int(yy)), (W, int(yy)), (200, 200, 200), 2)
    cv2.imwrite(path, cv2.resize(out, (W // 3, H // 3)))


def main():
    spec_path = sys.argv[1]
    spec = json.load(open(spec_path))
    work = os.path.join(ROOT, spec["work_dir"])
    os.makedirs(work, exist_ok=True)
    face, ft = detect(spec, work)
    z = layout(face)
    margin_v = H - z["captions"][3]
    popup_box = [round(z["popups"][i] / (W if i % 2 == 0 else H), 3) for i in range(4)]
    title_y = round(z["title"][1] / H, 3)
    if ft:
        img = frame_at(os.path.join(os.path.expandvars(spec["source_dir"]), ft[0]), ft[1])
        if img is not None:
            draw(img, z, os.path.join(work, "zones.png"))
    print(f"face (no-go): {z['face']}")
    print(f"title zone: {z['title']}  ->  title.y {title_y}")
    print(f"caption zone: {z['captions']}  ->  caption_margin_v {margin_v}")
    print(f"pop-up zone: {z['popups']}  ->  pop-up box {popup_box}")
    if z.get("note"):
        print("note:", z["note"])
    for k in ("note_captions", "note_framing"):
        if k in z:
            print("note:", z[k])
    print(f"check image: {os.path.join(spec['work_dir'], 'zones.png')}")
    if "--apply" in sys.argv:
        spec["zones"] = z
        spec["caption_margin_v"] = margin_v
        spec.setdefault("popup_box", popup_box)
        json.dump(spec, open(spec_path, "w"), indent=2)
        print(f"wrote zones, caption_margin_v and popup_box into {spec_path}")


if __name__ == "__main__":
    main()
