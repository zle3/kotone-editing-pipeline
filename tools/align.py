#!/usr/bin/env python3
"""Snap Whisper word starts to real speech onsets in the audio (fixes captions that run early or late).

Whisper word timestamps drift by 0.2-0.7s around pauses: the first word after a pause often starts too early
(silence is folded into it) or too late. This finds every onset in the audio (speech after >=0.16s of quiet)
and moves the nearest word start (within 0.55s) onto it. Earlier words are clipped so they end before it.

Usage: python3 tools/align.py <clip.MOV> <clip.json>   (rewrites the json in place; keeps a .orig.json once)
Called automatically by transcribe.py.
"""
import array, json, math, os, shutil, subprocess, sys

SR, HOP = 16000, 320  # 20 ms frames


def onsets(media):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", media, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = array.array("h", raw)
    db = [20 * math.log10(math.sqrt(sum(x * x for x in a[i:i + HOP]) / HOP) / 32768 + 1e-9)
          for i in range(0, len(a) - HOP, HOP)]
    if not db:
        return [], [], 0
    p = sorted(db)
    lo, hi = p[int(len(p) * 0.1)], p[int(len(p) * 0.9)]
    q, sp = lo + 6, max(lo + 10, hi - 12)  # quiet / speech thresholds from this clip's own noise and voice levels
    out, quiet = [], 0
    for i, v in enumerate(db):
        if v < q:
            quiet += 1
        elif v > sp:
            if quiet >= 8:
                # walk back to where the level first left the noise floor
                j = i
                while j > 0 and db[j - 1] > q:
                    j -= 1
                out.append(j * HOP / SR)
            quiet = 0
    return out, db, q


def align(media, path):
    d = json.load(open(path))
    words = [w for s in d["segments"] for w in s["words"]]
    if not words:
        return 0
    orig = path.replace(".json", ".orig.json")
    if not os.path.exists(orig):
        shutil.copy(path, orig)
    moved = 0
    ons, db, q = onsets(media)
    for t in ons:
        # the word being spoken at the onset: if Whisper started it early, silence was folded into its start
        a = next((i for i, w in enumerate(words) if w["e"] > t), None)
        if a is not None and words[a]["s"] < t and t - words[a]["s"] <= 0.55 and \
                t < words[a]["e"] - 0.03:
            k = a
        else:  # otherwise the next word starts late: pull the nearest later start back onto the onset
            later = [i for i, w in enumerate(words) if w["s"] >= t]
            if not later:
                continue
            k = later[0]
        w = words[k]
        if abs(w["s"] - t) > 0.55 or abs(w["s"] - t) < 0.04:
            continue
        w["s"] = round(t, 3)
        w["e"] = max(w["e"], w["s"] + 0.08)
        if k > 0 and words[k - 1]["e"] > w["s"]:
            words[k - 1]["e"] = round(max(words[k - 1]["s"] + 0.05, w["s"] - 0.01), 3)
        moved += 1
    # words Whisper placed entirely in silence: move onto the next onset (the word really starts there)
    fr = lambda x: min(len(db) - 1, max(0, int(x * SR / HOP)))
    for k, w in enumerate(words):
        span = db[fr(w["s"]):fr(w["e"]) + 1]
        if len(span) < 3 or sum(v < q + 3 for v in span) < 0.7 * len(span):  # mostly silent
            continue
        nxt = next((t for t in ons if w["s"] < t <= w["e"] + 0.8), None)  # only ever move later, onto speech
        if nxt is None:
            continue
        nxt_s = words[k + 1]["s"] if k + 1 < len(words) else 1e9
        if nxt_s <= nxt + 0.08:  # the next word already sits on that onset: ambiguous, leave it
            continue
        w["s"], w["e"] = round(nxt, 3), round(min(nxt + min(w["e"] - w["s"], 0.3), nxt_s - 0.01), 3)
        moved += 1
    moved += extend_ends(words, db, q)
    json.dump(d, open(path, "w"))
    return moved


def extend_ends(words, db, q):
    """Whisper ends words early (trailing s/t/th get clipped by the cut): extend each end while the audio is
    still above the noise floor, up to the next word or +0.4s."""
    fr = lambda x: min(len(db) - 1, max(0, int(x * SR / HOP)))
    n = 0
    for k, w in enumerate(words):
        limit = min(words[k + 1]["s"] - 0.01 if k + 1 < len(words) else 1e9, w["e"] + 0.4)
        e, i = w["e"], fr(w["e"])
        while i < len(db) - 1 and db[i] > q and (i + 1) * HOP / SR <= limit:
            i += 1
        e = max(e, round(i * HOP / SR, 3))
        if e > w["e"] + 0.03:
            w["e"] = e
            n += 1
    return n


def extend_only(media, path):
    """Run just the end extension (keeps manual start fixes)."""
    d = json.load(open(path))
    words = [w for s in d["segments"] for w in s["words"]]
    _, db, q = onsets(media)
    n = extend_ends(words, db, q)
    json.dump(d, open(path, "w"))
    return n


if __name__ == "__main__":
    if "--ends-only" in sys.argv:
        print(f"align: {extend_only(sys.argv[1], sys.argv[2])} word ends extended")
    else:
        print(f"align: {align(sys.argv[1], sys.argv[2])} words snapped to audio")
