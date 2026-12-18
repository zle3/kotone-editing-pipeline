#!/usr/bin/env python3
"""Check a finished render before anyone watches it.  python tools/qa.py <video>

For every piece of the edit (one line or take):
  - CUT EDGE: is there sound in the source right at the cut? (a word clipped at the start or end)
  - CONTENT: transcribe exactly that stretch of the render and compare it with what should be there.
    Too different = wrong take or missing words. Much longer = a doubled word or a leftover restart.
Prints a pass/fail list and writes work/<video>/qa.txt. Exit code 1 if anything failed.
"""
import array, difflib, json, math, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw  # noqa: E402

SR = 16000


def pcm(path, start=None, dur=None):
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{start:.3f}"] if start is not None else []) + \
          (["-t", f"{dur:.3f}"] if dur is not None else []) + ["-i", path, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    return array.array("h", subprocess.run(cmd, capture_output=True, check=True).stdout)


def db(a):
    return 20 * math.log10(max(1.0, math.sqrt(sum(x * x for x in a) / max(len(a), 1))))


def norm(s):
    return re.sub(r"[^\w' ]", " ", s.lower()).split()


def main():
    video = sys.argv[1]
    spec = json.load(open(os.path.join(hw.ROOT, "projects", video, "edit.json")))
    src = os.path.expandvars(spec["source_dir"])
    out = os.path.expandvars(spec["output"])
    work = os.path.join(hw.ROOT, spec["work_dir"])
    if not os.path.exists(out):
        sys.exit(f"no render yet: {out}")

    from faster_whisper import WhisperModel
    gpu = hw.has_cuda()
    model = WhisperModel(hw.speech_model(gpu), device="cuda" if gpu else "cpu",
                         compute_type="float16" if gpu else "int8")
    full = pcm(out)
    import numpy as np
    audio = np.frombuffer(full.tobytes(), np.int16).astype(np.float32) / 32768.0

    lines, fails, t = [], 0, 0.0
    floors = {}
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import render  # the same cut ranges the render used (voice-snapped edges, trimmed pauses)
    for i, c in enumerate(spec["clips"], 1):
        path = os.path.join(src, c["file"])
        jw = render.transcript_words(work, c["file"], spec)
        if c.get("mode") == "talk":
            mic = os.path.splitext(path)[0] + ".mic.wav"
            mic = mic if os.path.exists(mic) and not c.get("phone_audio") else None
            kw = [w for w in jw if not any(c0 <= (w["s"] + w["e"]) / 2 <= c1 for c0, c1 in c.get("cut", []))]
            ranges = render.talk_keep(kw, c, 1e9, render.loudness(mic or path))
        else:
            ranges = [c["trim"]]
        s, e = ranges[0][0], ranges[-1][1]
        length = sum(b - a for a, b in ranges)
        if path not in floors:  # the room's quiet level, per clip
            whole = pcm(path)
            frames = sorted(db(whole[k:k + 320]) for k in range(0, len(whole) - 320, 3200))
            floors[path] = frames[int(len(frames) * 0.1)] if frames else 40
        quiet = floors[path] + 6
        problems = []
        if db(pcm(path, s, 0.06)) > quiet:
            problems.append("sound at the start cut (clipped start?)")
        if db(pcm(path, e - 0.06, 0.06)) > quiet:
            problems.append("sound at the end cut (clipped word?)")
        # what should be heard: the caption words of this piece
        words = [w["w"].strip() for w in jw if s <= (w["s"] + w["e"]) / 2 <= e]
        want = norm(" ".join(words))
        seg = audio[int(t * SR):int((t + length) * SR)]
        res, _ = model.transcribe(seg, language=hw.LANG, vad_filter=False, condition_on_previous_text=False, beam_size=5)
        heard = norm(" ".join(r.text for r in res))
        sim = difflib.SequenceMatcher(None, want, heard, autojunk=False).ratio() if want else 1.0
        if want and sim < 0.7:
            problems.append(f"content differs ({sim:.0%} match)")
        if want and len(heard) > len(want) * 1.3 + 1:
            problems.append("extra words (doubled word or leftover restart?)")
        if want and heard:
            blocks = [b for b in difflib.SequenceMatcher(None, want, heard, autojunk=False).get_matching_blocks() if b.size]
            if blocks and blocks[0].b >= 2:
                problems.append(f"extra words before the line: \"{' '.join(heard[:blocks[0].b])}\"")
            if blocks and len(heard) - (blocks[-1].b + blocks[-1].size) >= 2:
                problems.append(f"extra words after the line: \"{' '.join(heard[blocks[-1].b + blocks[-1].size:])}\"")
        # a long silence inside a piece = dead air or an abandoned attempt that was cut out by the speech model only
        fr = [db(full[k:k + 1600]) for k in range(int(t * SR), int((t + length) * SR) - 1600, 1600)]
        if len(fr) > 20:
            lo, hi = sorted(fr)[int(len(fr) * 0.1)], sorted(fr)[int(len(fr) * 0.9)]
            quiet_run = run = 0
            for v in fr[3:-3]:  # ignore the deliberate room at both ends
                run = run + 1 if v < lo + (hi - lo) * 0.25 else 0
                quiet_run = max(quiet_run, run)
            if quiet_run * 0.1 > 1.5:
                problems.append(f"{quiet_run * 0.1:.1f}s of silence inside")
        ok = not problems
        fails += not ok
        lines.append(f"{'PASS' if ok else 'FAIL'} {i:2d} {t:6.1f}s  \"{' '.join(words)}\"" +
                     ("" if ok else f"\n         heard: \"{' '.join(heard)}\"\n         " + "; ".join(problems)))
        t += length
    lines.append(f"\n{len(spec['clips']) - fails}/{len(spec['clips'])} pieces pass" + ("" if not fails else ": fix the FAIL lines before posting"))
    ov_path = os.path.join(work, "overlaps.json")  # written by render.py: text and pictures covering each other
    overlaps = json.load(open(ov_path)) if os.path.exists(ov_path) else []
    for o in overlaps:
        lines.append(f"FAIL overlap: {o}  (move one, or add \"overlap\": true to it if intended)")
    lines.append("no overlapping text or pictures" if not overlaps else f"{len(overlaps)} overlap(s): fix before posting")
    fails += len(overlaps)
    open(os.path.join(work, "qa.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
