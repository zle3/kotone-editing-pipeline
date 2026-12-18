#!/usr/bin/env python3
"""Build a video's edit from its raw clips, in one of two modes.

  python tools/assemble.py <video>            script mode if videos/<video>/script.txt exists, otherwise no-script mode
  python tools/assemble.py <video> --pick 3=2 choose take 2 for script line 3 (see the report), then rebuild

How it works (both modes):
  1. Each clip is split into takes by sound: speech separated by a pause of 0.7s or more. Split by loudness, not by the
     speech model, so takes never merge or vanish.
  2. Each take is transcribed on its own.
  3. Cut points sit in real silence (start/end of the sound, plus a little room), never inside a word.
Script mode (script.txt, one spoken line per line; lines starting with # or [ are notes and are skipped):
  every take is matched to a script line; the LAST complete take of each line wins; captions use the script's words.
  Lines with no complete take, or two close takes, are listed in the report (export them with takes.py and pick).
No-script mode: takes are kept in recorded order; a take that restarts an earlier one replaces it (last attempt wins);
  false starts (a take that the next one begins the same way and goes further) are dropped. Captions = what was said.
Writes:  projects/<video>/edit.json (render it with render.py)  and  work/<video>/report.txt
"""
import argparse, array, difflib, glob, json, math, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw  # noqa: E402  (UTF-8 on Windows, videos folder)

SR, HOP = 16000, 320            # 20 ms loudness frames
MIN_PAUSE = 0.7                 # silence that separates two takes
PRE, POST = 0.15, 0.30          # room kept before the first sound and after the last
VIDEO_EXT = (".mov", ".mp4", ".m4v", ".mkv")


NUM = {str(i): w for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                          "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
FILLER = {"hmm", "mm", "mmm", "hm", "uh", "um", "mhm", "huh", "ah", "oh", "okay", "ok"}


def norm(s):
    s = re.sub(r"(\d+)\s*tb\b", r"\1 terabytes", s.lower().replace("’", "'"))
    return [NUM.get(w, w) for w in re.sub(r"[^\w' ]", " ", s).split()]  # \w: letters of any language


def audio(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return array.array("h", raw)


def takes_by_sound(a):
    """(start, end) seconds of each stretch of speech, split at pauses >= MIN_PAUSE."""
    db = [20 * math.log10(max(1.0, math.sqrt(sum(x * x for x in a[i:i + HOP]) / HOP)))
          for i in range(0, len(a) - HOP, HOP)]
    if not db:
        return []
    p = sorted(db)
    floor, loud = p[int(len(p) * 0.1)], p[int(len(p) * 0.95)]
    thr = floor + max(4.0, (loud - floor) * 0.25)  # adapts to the room and the mic
    on = [d > thr for d in db]
    spans, i, f = [], 0, HOP / SR
    while i < len(on):
        if not on[i]:
            i += 1
            continue
        j = i
        while j < len(on) and on[j]:
            j += 1
        spans.append([i * f, j * f])
        i = j
    merged = []
    for s, e in spans:  # short pauses stay inside a take
        if merged and s - merged[-1][1] < MIN_PAUSE:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if e - s >= 0.3]  # clicks and bumps are not takes


def transcribe_takes(model, a, spans):
    import numpy as np
    pcm = np.frombuffer(a.tobytes(), np.int16).astype(np.float32) / 32768.0
    out = []
    for s, e in spans:
        seg = pcm[int(max(s - 0.1, 0) * SR):int((e + 0.1) * SR)]
        res, _ = model.transcribe(seg, language=hw.LANG, word_timestamps=True, vad_filter=False,
                                  condition_on_previous_text=False, beam_size=5)
        words = []
        for r in res:
            if r.no_speech_prob > 0.8 and r.avg_logprob < -1.0:
                continue  # breath or noise the model "heard" as words
            words += [{"w": w.word, "s": round(s - 0.1 + w.start, 3), "e": round(s - 0.1 + w.end, 3)} for w in r.words]
        out.append({"s": round(s, 3), "e": round(e, 3), "words": words,
                    "text": " ".join(w["w"].strip() for w in words)})
    return out


PCM = {}


def quietest(clip, a, b):
    """Time of the quietest 60 ms between a and b (seconds): where to cut between two phrases in one take."""
    pcm = PCM[clip]
    a, b = max(a, 0), max(b, a + 0.07)
    best, t = None, a
    while t + 0.06 <= b:
        seg = pcm[int(t * SR):int((t + 0.06) * SR)]
        e = sum(x * x for x in seg) / max(len(seg), 1)
        if best is None or e < best[0]:
            best = (e, t + 0.03)
        t += 0.02
    return best[1] if best else (a + b) / 2


def similarity(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def coverage(line, take):
    """Share of the script line's words that appear, in order, in the take."""
    m = difflib.SequenceMatcher(None, line, take, autojunk=False)
    return sum(b.size for b in m.get_matching_blocks()) / max(len(line), 1)


def script_words(line_text, words):
    """Caption words = the script's words, timed by the spoken words they match."""
    sw = line_text.split()
    sn, wn = [norm(x)[0] if norm(x) else "" for x in sw], [norm(w["w"])[0] if norm(w["w"]) else "" for w in words]
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sn, wn, autojunk=False).get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            out += [{"w": " " + sw[i], "s": words[j]["s"], "e": words[j]["e"]} for i, j in zip(range(i1, i2), range(j1, j2))]
        elif op in ("replace", "insert") and words:
            # script words the model missed or heard differently: spread them over the matching spoken stretch
            s = words[j1]["s"] if j1 < len(words) else (out[-1]["e"] if out else words[0]["s"])
            e = words[j2 - 1]["e"] if j2 > j1 else (words[j1]["s"] if j1 < len(words) else s + 0.3 * (i2 - i1))
            step = max(e - s, 0.15 * (i2 - i1)) / (i2 - i1)
            out += [{"w": " " + sw[i1 + k], "s": round(s + k * step, 3), "e": round(s + (k + 1) * step, 3)}
                    for k in range(i2 - i1)]
    return sorted(out, key=lambda w: w["s"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--pick", action="append", default=[], help="LINE=TAKE from the report, e.g. 3=2")
    ap.add_argument("--model", default=None)
    a = ap.parse_args()

    src = os.path.join(hw.MEDIA, a.video)
    work = os.path.join(hw.ROOT, "work", a.video)
    edit_dir = os.path.join(work, "edit")  # caption words of the chosen takes; full transcripts stay in work/<video>
    os.makedirs(edit_dir, exist_ok=True)
    proj = os.path.join(hw.ROOT, "projects", a.video)
    os.makedirs(work, exist_ok=True)
    os.makedirs(proj, exist_ok=True)
    clips = sorted(p for p in glob.glob(os.path.join(src, "*")) if p.lower().endswith(VIDEO_EXT))
    if not clips:
        sys.exit(f"no video files in {src}")

    # 1+2: takes by sound, transcribed one by one (cached per clip)
    cache = os.path.join(work, "takes.json")
    found = json.load(open(cache)) if os.path.exists(cache) else {}
    todo = [c for c in clips if os.path.basename(c) not in found]
    if todo:
        from faster_whisper import WhisperModel
        gpu = hw.has_cuda()
        name = a.model or hw.speech_model(gpu)
        print(f"speech model: {name} on {'GPU' if gpu else 'CPU'}", flush=True)
        model = WhisperModel(name, device="cuda" if gpu else "cpu", compute_type="float16" if gpu else "int8")
        for c in todo:
            pcm = audio(c)
            spans = takes_by_sound(pcm)
            found[os.path.basename(c)] = transcribe_takes(model, pcm, spans)
            print(f"{os.path.basename(c)}: {len(spans)} takes", flush=True)
        json.dump(found, open(cache, "w"), indent=1)
    takes = [dict(t, clip=clip, n=i) for clip in sorted(found) for i, t in enumerate(found[clip]) if t["words"]]
    for c in clips:
        if os.path.basename(c) in found:
            PCM[os.path.basename(c)] = audio(c)

    script_path = os.path.join(src, "script.txt")
    report, chosen = [], []  # chosen: (clip, start, end, caption words, label)
    if os.path.exists(script_path):
        lines = [l.strip() for l in open(script_path) if l.strip() and not l.strip().startswith(("#", "["))]
        picks = {int(k): int(v) for k, v in (p.split("=") for p in a.pick)}
        report.append(f"SCRIPT MODE: {len(lines)} lines, {len(takes)} takes")
        for li, line in enumerate(lines, 1):
            ln = norm(line)
            cands = []
            for k in range(len(takes)):  # a line can span up to 3 takes (a long pause inside a sentence)
                for n in range(1, 4):
                    grp = takes[k:k + n]
                    if len(grp) < n or len({t["clip"] for t in grp}) > 1:
                        break
                    if any(b["s"] - a["e"] > 2.0 for a, b in zip(grp, grp[1:])):
                        break  # a line doesn't pause 2s mid-sentence: that's an abandoned attempt, then the real one
                    ws = [w for t in grp for w in t["words"]]
                    toks = [(tok, wi) for wi, w in enumerate(ws) for tok in norm(w["w"])]
                    tn = [x[0] for x in toks]
                    blocks = [b for b in difflib.SequenceMatcher(None, ln, tn, autojunk=False).get_matching_blocks() if b.size]
                    if not blocks:
                        continue
                    # the part of the take that is this line: drops a restart before it or the next line after it
                    j0, j1 = blocks[0].b, blocks[-1].b + blocks[-1].size - 1
                    sub = tn[j0:j1 + 1]
                    cov = coverage(ln, sub)
                    if cov >= 0.85 and len(sub) <= len(ln) * 1.25 + 2:
                        w0, w1 = toks[j0][1], toks[j1][1]
                        cands.append((grp, cov, similarity(ln, sub), ws, w0, w1))
            # the same stretch found as 1, 2 or 3 takes: keep the tightest one per starting take
            best = {}
            for cand in cands:  # the same take found several ways (ends in the same place): keep the shortest
                grp, ws, w0, w1 = cand[0], cand[3], cand[4], cand[5]
                key = (grp[0]["clip"], round(ws[w1]["e"], 1))
                if key not in best or ws[w0]["s"] > best[key][3][best[key][4]]["s"]:
                    best[key] = cand
            opts = sorted(best.values(), key=lambda x: (x[0][0]["clip"], x[3][x[4]]["s"]))
            if not opts:
                report.append(f"  line {li}: NO COMPLETE TAKE  \"{line}\"")
                continue
            pick = picks.get(li, len(opts))  # default: the last complete take
            grp, _, _, ws, w0, w1 = opts[min(pick, len(opts)) - 1]
            clip = grp[0]["clip"]
            # cut points: the sound's own start/end when the line fills the take, else the quietest moment
            # between the line and the restart (or next line) it shares the take with
            start = grp[0]["s"] if w0 == 0 else quietest(clip, ws[w0 - 1]["e"], ws[w0]["s"] + 0.05) + PRE
            end = min(grp[-1]["e"], ws[w1]["e"] + 0.6) if w1 == len(ws) - 1 else quietest(clip, ws[w1]["e"] + 0.1, ws[w1 + 1]["s"]) - POST
            words = script_words(line, ws[w0:w1 + 1])
            chosen.append((clip, start, end, words, f"line {li}"))
            note = "" if len(opts) == 1 else f"  ({len(opts)} takes, using {min(pick, len(opts))}" + \
                (", pick with --pick" if li not in picks else "") + ")"
            report.append(f"  line {li}: {clip} {start:.1f}-{end:.1f}{note}  \"{line}\"")
            for oi, o in enumerate(opts, 1):
                report.append(f"      take {oi}: {o[0][0]['clip']} {o[3][o[4]]['s']:.1f}s  \"{' '.join(w['w'].strip() for w in o[3][o[4]:o[5] + 1])}\"")
    else:
        report.append(f"NO-SCRIPT MODE: {len(takes)} takes")
        keep = []
        for t in takes:
            tn = norm(t["text"])
            if not [w for w in tn if w not in FILLER]:
                report.append(f"  dropped (filler): \"{t['text']}\"")
                continue
            if t["text"].rstrip().endswith(("...", "…")) or (tn[-1] in {"so", "and", "but", "the", "a", "to"} and len(tn) < 6):
                report.append(f"  dropped (unfinished): \"{t['text']}\"")
                continue
            # a fuller retake replaces every recent attempt it covers (same clip, last 3 minutes)
            for k in range(len(keep) - 1, -1, -1):
                kp = keep[k]
                if kp["clip"] != t["clip"] or t["s"] - kp["e"] > 180:
                    break
                kn = norm(kp["text"])
                same_open = len(kn) >= 3 and kn[:3] == tn[:3] and similarity(kn, tn) > 0.55  # reworded retake
                if coverage(kn, tn) >= 0.75 or similarity(kn, tn) > 0.7 or same_open:
                    report.append(f"  replaced by a later take: \"{kp['text']}\"")
                    keep.pop(k)
            keep.append(t)
        # a retake split over two or three takes (pause in the middle) also replaces the earlier attempt
        k = 0
        while k < len(keep):
            kn, gone = norm(keep[k]["text"]), False
            for n in (2, 3):
                nxt = keep[k + 1:k + 1 + n]
                if len(nxt) == n and all(x["clip"] == keep[k]["clip"] for x in nxt) and nxt[0]["s"] - keep[k]["e"] < 180 \
                        and coverage(kn, norm(" ".join(x["text"] for x in nxt))) >= 0.8 and len(kn) >= 4:
                    report.append(f"  replaced by a later take: \"{keep[k]['text']}\"")
                    keep.pop(k)
                    gone = True
                    break
            k += 0 if gone else 1
        for t in keep:
            chosen.append((t["clip"], t["s"], t["e"], t["words"], "take"))
            report.append(f"  keep {t['clip']} {t['s']:.1f}-{t['e']:.1f}  \"{t['text']}\"")

    # captions: one json per clip with only the chosen words (render.py reads <work_dir>/<clip>.json)
    per_clip = {}
    for clip, s, e, words, _ in chosen:
        per_clip.setdefault(clip, []).extend(words)
    for clip, words in per_clip.items():
        json.dump({"segments": [{"s": w["s"], "e": w["e"], "text": w["w"], "words": [w]} for w in sorted(words, key=lambda w: w["s"])]},
                  open(os.path.join(edit_dir, os.path.splitext(clip)[0] + ".json"), "w"))

    spec_path = os.path.join(proj, "edit.json")
    if os.path.exists(spec_path):
        spec = json.load(open(spec_path))
    else:  # new video: template + the owner's caption choice from setup ("word" or "phrase")
        spec = json.load(open(os.path.join(hw.ROOT, "projects", "_template", "edit.json")))
        spec["caption_style"] = hw.CONFIG.get("captions", spec.get("caption_style", "phrase"))
    spec.update(source_dir=f"$KOTONE_MEDIA/{a.video}", work_dir=f"work/{a.video}/edit",
                output=f"$KOTONE_MEDIA/{a.video}/export/{a.video}.mp4")
    # each kept line is one continuous piece cut in silence: trim = sound start/end plus room, nothing cut inside it
    spec["clips"] = [{"file": clip, "mode": "talk", "trim": [round(max(s - PRE, 0), 3), round(e + POST, 3)],
                      "max_gap": 99, "pad": [9, 9], "label": label} for clip, s, e, _, label in chosen]
    if spec["clips"]:
        spec["clips"][-1]["tail"] = spec["clips"][-1].get("tail", 2.0)
    if os.path.exists(spec_path) and json.load(open(spec_path)).get("clips") and not json.load(open(spec_path)).get("assembled"):
        spec_path = os.path.join(proj, "edit.assembled.json")  # never overwrite a hand-made edit
    spec["assembled"] = True
    json.dump(spec, open(spec_path, "w"), indent=2)
    report.append(f"-> {spec_path} ({len(chosen)} pieces). Render: python tools/render.py {spec_path}")
    if spec["clips"]:  # place title, captions and pop-ups around the speaker's face (caption/framing guide)
        z = subprocess.run([sys.executable, os.path.join(hw.ROOT, "tools", "zones.py"), spec_path, "--apply"],
                           capture_output=True, text=True)
        report += [l for l in z.stdout.splitlines() if l.startswith("note:")] if z.returncode == 0 else \
            ["zones: skipped (" + (z.stderr.strip().splitlines() or ["error"])[-1] + "); captions use the default spot"]
    open(os.path.join(work, "report.txt"), "w").write("\n".join(report) + "\n")
    print("\n".join(report))


if __name__ == "__main__":
    main()
