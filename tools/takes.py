#!/usr/bin/env python3
"""Export every take of one line so the owner can pick, without a full render.

  python tools/takes.py my-video "so why let ai do it"            # search every transcribed clip that day
  python tools/takes.py my-video "so why let ai" --clip IMG_0738   # one clip only

Finds each place the phrase starts in work/<video>/<clip>.json (word match, punctuation and case ignored),
cuts it from the source (from 0.25s before the phrase to the next pause over 1s, at most 12s),
labels it "Take N  IMG_xxxx 1:05.3", and writes:
  <videos folder>/<video>/export/takes/<slug>/takeN.mp4   one file per take
  <videos folder>/<video>/export/takes/<slug>/all.mp4     every take back to back, to watch in one go
The label's source time is what goes into the spec's "trim".
"""
import argparse, glob, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw  # noqa: E402
MEDIA = hw.MEDIA
FONT = os.path.join(ROOT, "assets/fonts/Montserrat.ttf")


def norm(w):
    return re.sub(r"[^\w']", "", w.lower())


ap = argparse.ArgumentParser()
ap.add_argument("video", help="folder name inside your videos folder")
ap.add_argument("phrase")
ap.add_argument("--clip", help="clip name without extension")
ap.add_argument("--max", type=float, default=12.0, help="longest take, seconds")
a = ap.parse_args()

want = [norm(w) for w in a.phrase.split() if norm(w)]
src, work = os.path.join(MEDIA, a.video), os.path.join(ROOT, "work", a.video)
slug = "-".join(want[:6])
out = os.path.join(src, "export", "takes", slug)
os.makedirs(out, exist_ok=True)

takes = []
for js in sorted(glob.glob(os.path.join(work, "*.json"))):
    name = os.path.basename(js)[:-5]
    if "." in name or (a.clip and name != a.clip):
        continue
    media = next((p for p in glob.glob(os.path.join(src, name + ".*")) if not p.endswith((".json", ".wav"))), None)
    if not media:
        continue
    words = [w for s in json.load(open(js))["segments"] for w in s["words"]]
    keys = [norm(w["w"]) for w in words]
    for i in range(len(words) - len(want) + 1):
        if keys[i:i + len(want)] != want:
            continue
        s, j = words[i]["s"], i + len(want) - 1
        while j + 1 < len(words) and words[j + 1]["s"] - words[j]["e"] < 1.0 and words[j + 1]["e"] - s < a.max:
            j += 1  # run on to the end of the sentence: next pause over 1s
        if takes and takes[-1][0] == name and s - 0.25 < takes[-1][3]:  # a restart inside the previous take ends it
            p = takes[-1]
            takes[-1] = (p[0], p[1], p[2], s - 0.25, [w for w in p[4] if w["e"] <= s])
        takes.append((name, media, max(s - 0.25, 0), words[j]["e"] + 0.35,
                      words[i:j + 1]))

if not takes:
    raise SystemExit(f"'{a.phrase}' not found in work/{a.video} transcripts")

files = []
for n, (name, media, s, e, ws) in enumerate(takes, 1):
    text = " ".join(w["w"].strip() for w in ws)
    f = os.path.join(out, f"take{n}.mp4")
    label = f"Take {n}  {name} {int(s // 60)}\\:{s % 60:04.1f}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s:.3f}", "-t", f"{e - s:.3f}", "-i", media,
                    "-vf", f"scale=720:-2,drawtext=fontfile='{hw.ffmpeg_path(FONT)}':text='{label}':x=(w-tw)/2:y=60:fontsize=40:"
                           "fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=14",
                    "-af", "afade=t=in:d=0.01", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", f], check=True)
    files.append(f)
    print(f"take{n}: {name} trim [{s:.2f}, {e:.2f}]  {text}")

lst = os.path.join(out, "list.txt")
open(lst, "w").write("".join(f"file '{f}'\n" for f in files))
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                os.path.join(out, "all.mp4")], check=True)
os.remove(lst)
print(f"-> {out} ({len(files)} takes; all.mp4 plays them back to back)")
