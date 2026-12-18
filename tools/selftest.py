#!/usr/bin/env python3
"""Self-test: edit a generated recording with real editing problems and check the result against the right answer.

The recording (Windows computer voice, no camera needed) contains a restart, a filler take, a reworded retake and
pauses. It is edited twice, with a script and without one, rendered, and checked by qa.py. The test passes only if
both edits keep exactly the right takes, in order, and every line passes the check.

  python tools/selftest.py            run it (setup does this at the end)
Exit code 0 = pass. Output: one line per step, then PASS or FAIL with the reason.
"""
import json, os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw

# what is "said", in order; keep = the take a good edit uses
TAKES = [
    ("So I started looking for an", False),                  # restart
    ("So I started looking for an editor.", True),
    ("Um.", False),                                          # filler
    ("I never hired one. Way too expensive.", False),        # replaced by the reworded retake below
    ("I never hired one. It was way too expensive.", True),
    ("But there is one thing I will never let it do.", True),
]
SCRIPT = [t for t, keep in TAKES if keep]
GAP = 1.6  # seconds of silence between takes


def step(msg):
    print(f"        {msg}", flush=True)


def win_path(p):
    return p if os.name == "nt" else subprocess.run(["wslpath", "-w", p], capture_output=True, text=True).stdout.strip()


def speak(lines, folder):
    """One wav per line with the Windows speech voice (macOS `say` when there's no PowerShell, for testing on a Mac)."""
    ps = shutil.which("powershell") or shutil.which("powershell.exe")
    if not ps:
        say = shutil.which("say")
        if not say:
            return None
        wavs = [os.path.join(folder, f"t{i}.wav") for i in range(len(lines))]
        for line, w in zip(lines, wavs):
            subprocess.run([say, "--data-format=LEI16@22050", "-o", w, line], capture_output=True)
        return wavs if all(os.path.exists(w) for w in wavs) else None
    cmds = ["Add-Type -AssemblyName System.Speech", "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer", "$s.Rate = 1"]
    wavs = []
    for i, line in enumerate(lines):
        w = os.path.join(folder, f"t{i}.wav")
        wavs.append(w)
        cmds += [f"$s.SetOutputToWaveFile('{win_path(w)}')", f"$s.Speak('{line}')"]
    cmds.append("$s.Dispose()")
    subprocess.run([ps, "-NoProfile", "-Command", "; ".join(cmds)], capture_output=True)
    return wavs if all(os.path.exists(w) for w in wavs) else None


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def make_recording(folder):
    os.makedirs(folder, exist_ok=True)
    wavs = speak([t for t, _ in TAKES], folder)
    if not wavs:
        return None, "couldn't make the test voice (Windows speech)"
    spans, t, parts = [], 1.0, []
    for w in wavs:
        d = duration(w)
        spans.append((t, t + d))
        t += d + GAP
    # silence, then each take with a gap after it
    inputs, filt = [], []
    for i, w in enumerate(wavs):
        inputs += ["-i", w]
        filt.append(f"[{i}]aresample=48000,apad=pad_dur={GAP}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(wavs))) + f"concat=n={len(wavs)}:v=0:a=1,adelay=1000:all=1[out]")
    clip = os.path.join(folder, "recording.mp4")
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *inputs, "-f", "lavfi", "-i", "color=c=0x3b6e8f:s=1080x1920:r=30",
                        "-filter_complex", ";".join(filt), "-map", f"{len(wavs)}:v", "-map", "[out]", "-shortest",
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", clip],
                       capture_output=True, text=True)
    for w in wavs:
        os.remove(w)
    if r.returncode:
        return None, "ffmpeg couldn't build the test recording: " + r.stderr[-400:]
    return spans, None


def tool(name, *args):
    return subprocess.run([sys.executable, os.path.join(hw.ROOT, "tools", name), *args], cwd=hw.ROOT,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def check_edit(video, spans):
    spec = json.load(open(os.path.join(hw.ROOT, "projects", video, "edit.json"), encoding="utf-8"))
    used = []
    for c in spec["clips"]:
        s, e = c["trim"]
        mid = (s + e) / 2
        hit = [i for i, (a, b) in enumerate(spans) if a - 0.5 <= mid <= b + 0.5]
        used.append(hit[0] if hit else None)
    used = [u for k, u in enumerate(used) if k == 0 or u != used[k - 1]]  # one take split at a pause = one take
    want = [i for i, (_, keep) in enumerate(TAKES) if keep]
    if used != want:
        names = lambda ix: ", ".join(f'"{TAKES[i][0]}"' if i is not None else "(unknown)" for i in ix)
        return f"kept the wrong takes: {names(used)}; expected {names(want)}"
    return None


def main():
    folders = {m: os.path.join(hw.MEDIA, f"_selftest-{m}") for m in ("script", "noscript")}
    for m, f in folders.items():  # start clean: old edits would keep old settings
        for d in (f, os.path.join(hw.ROOT, "projects", f"_selftest-{m}"), os.path.join(hw.ROOT, "work", f"_selftest-{m}")):
            shutil.rmtree(d, ignore_errors=True)
    step("making a test recording with a restart, an 'um' and a retake...")
    spans, err = make_recording(folders["script"])
    if err:
        print("FAIL: " + err)
        return 1
    os.makedirs(folders["noscript"], exist_ok=True)
    shutil.copy(os.path.join(folders["script"], "recording.mp4"), folders["noscript"])
    open(os.path.join(folders["script"], "script.txt"), "w", encoding="utf-8").write("\n".join(SCRIPT) + "\n")
    problems = []
    for mode in ("script", "noscript"):
        video = f"_selftest-{mode}"
        label = "with a script" if mode == "script" else "without a script"
        step(f"editing it {label}...")
        r = tool("assemble.py", video)
        if r.returncode:
            problems.append(f"{label}: assemble failed: {(r.stdout + r.stderr)[-600:]}")
            continue
        bad = check_edit(video, spans)
        if bad:
            problems.append(f"{label}: {bad}")
            continue
        step(f"rendering ({label})...")
        r = tool("render.py", os.path.join("projects", video, "edit.json"))
        if r.returncode:
            problems.append(f"{label}: render failed: {(r.stdout + r.stderr)[-600:]}")
            continue
        step(f"checking every line ({label})...")
        r = tool("qa.py", video)
        if r.returncode:
            problems.append(f"{label}: check failed:\n{r.stdout[-800:]}")
    if problems:
        print("FAIL:\n" + "\n".join("  - " + p for p in problems))
        return 1
    print("PASS: both edits kept the right takes and every line passed. Test videos: " +
          ", ".join(os.path.join(f, "export") for f in folders.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
