#!/usr/bin/env python3
"""Set up (or check) the editor on this computer. Safe to run again any time.

  python setup.py                          first setup, or repair: clips and videos go in .\\videos (inside this folder)
  python setup.py --videos "D:\\Footage"   keep clips and videos on another drive instead
  python setup.py --check                  check everything, change nothing

Steps: Windows check -> ffmpeg + git -> Python packages in .venv -> NVIDIA GPU (optional) -> speech model ->
config.json + your folders -> self-test (a recording with retakes, edited with and without a script).
It never installs system programs itself: when ffmpeg or git is missing it prints the one command to run.
"""
import argparse, json, os, platform, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == "nt"
VENV = os.path.join(ROOT, ".venv")
VPY = os.path.join(VENV, "Scripts", "python.exe") if WIN else os.path.join(VENV, "bin", "python")
CONFIG = os.path.join(ROOT, "config.json")
status = []


def ok(step, msg=""):
    status.append(("OK", step, msg))
    print(f"  OK    {step}{': ' + msg if msg else ''}", flush=True)


def need(step, msg):
    status.append(("NEED", step, msg))
    print(f"  NEED  {step}: {msg}", flush=True)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


STEPS = 7
MODEL_GB = {"large-v3": 3.09, "large-v3-turbo": 1.62, "small.en": 0.48, "small": 0.48}


def step(n, title):
    print(f"\n[{n}/{STEPS}] {title}", flush=True)


def stream(cmd, show):
    """Run a command and print the lines that show progress (so nothing looks frozen). Returns (code, last lines)."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        tail = (tail + [line])[-30:]
        if line and show(line):
            print("        " + line.strip(), flush=True)
    return p.wait(), "\n".join(tail)


def folder_gb(path):
    total = 0
    for d, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return total / 1e9


def download_model(model):
    """Download the speech model in the background and print progress every few seconds."""
    import threading, time
    home = os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface")
    folder = os.path.join(os.environ.get("HF_HUB_CACHE") or os.path.join(home, "hub"), f"models--Systran--faster-whisper-{model}")
    xet = os.environ.get("HF_XET_CACHE") or os.path.join(home, "xet")  # chunks land here first with the fast downloader
    xet0 = folder_gb(xet)
    size = MODEL_GB.get(model, 1.0)
    result = {}
    t = threading.Thread(target=lambda: result.update(r=run([VPY, "-c", "from faster_whisper import WhisperModel; "
                                                                        f"WhisperModel('{model}', device='cpu', compute_type='int8')"])))
    t.start()
    last, quiet = -1, 0
    while t.is_alive():
        t.join(4)
        got = min(max(folder_gb(folder), folder_gb(xet) - xet0), size)
        pct = min(int(got / size * 100), 99)
        if pct != last or quiet >= 30:
            bar = "#" * (pct // 5) + "-" * (20 - pct // 5)
            print(f"        [{bar}] {got:.2f} / {size:.2f} GB  ({pct}%)" + ("  still downloading..." if pct == last else ""),
                  flush=True)
            last, quiet = pct, 0
        else:
            quiet += 4
    print(f"        [{'#' * 20}] {size:.2f} / {size:.2f} GB  (100%)", flush=True)
    return result["r"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", help="keep clips and finished videos in another folder (default: .\\videos)")
    ap.add_argument("--language", help="language you speak in your videos, e.g. en, es, fr (default en; others untested)")
    ap.add_argument("--captions", choices=["word", "phrase"],
                    help="caption style for new videos: one word at a time, or short phrases (default phrase)")
    ap.add_argument("--check", action="store_true", help="report only, change nothing")
    ap.add_argument("--skip-test", action="store_true")
    a = ap.parse_args()
    fix = not a.check
    if fix and os.path.exists(CONFIG):  # existing install (e.g. just updated): your own files first, before any check
        ensure_content()
    print("Kotone editor setup" + (" (check only, nothing changes)" if a.check else ""))
    print("Every step prints its progress. The first run takes 10-20 minutes, mostly downloads (about 5 GB with an"
          " NVIDIA GPU, about 1.6 GB without).", flush=True)
    cfg = json.load(open(CONFIG, encoding="utf-8")) if os.path.exists(CONFIG) else {}

    step(1, "Checking your system")
    if not WIN and not os.environ.get("KOTONE_ANY_OS"):
        need("system", f"this editor supports Windows only (the author doesn't own a Mac to test on). Found: {platform.system()}")
        return finish()
    if sys.version_info < (3, 10):
        need("python", f"Python 3.10 or newer needed, found {platform.python_version()}: winget install -e --id Python.Python.3.13")
        return finish()
    ok("Windows + Python", platform.python_version())

    step(2, "Checking ffmpeg (video tool) and git (downloads and updates)")
    for prog, wid in (("ffmpeg", "Gyan.FFmpeg"), ("git", "Git.Git")):
        if shutil.which(prog):
            ok(prog)
        else:
            need(prog, f"not installed. Install: winget install -e --id {wid}  (then open a new terminal and run setup again)")
    if any(x[0] == "NEED" for x in status):
        return finish()

    step(3, "Python packages (installed only inside this folder, in .venv)")
    gpu = bool(shutil.which("nvidia-smi")) and run(["nvidia-smi", "-L"]).returncode == 0
    if not os.path.exists(VPY):
        if not fix:
            need("packages", "not installed yet")
            return finish()
        print("        creating .venv", flush=True)
        subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
    reqs = ["-r", os.path.join(ROOT, "requirements.txt")] + (["-r", os.path.join(ROOT, "requirements-gpu.txt")] if gpu else [])
    if fix:
        print("        " + ("NVIDIA GPU found: includes the GPU libraries (about 2 GB)" if gpu else "no NVIDIA GPU: small install"),
              flush=True)
        code, tail = stream([VPY, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", *reqs],
                            lambda l: l.startswith(("Collecting", "Downloading", "Installing collected", "Successfully installed")))
        if code:
            need("packages", "pip install failed:\n" + tail[-1500:])
            return finish()
        ok("packages")
    elif run([VPY, "-c", "import faster_whisper, PIL, numpy"]).returncode == 0:
        ok("packages")
    else:
        need("packages", "missing (run setup without --check)")

    step(4, "Graphics card")
    if gpu:
        r = run([VPY, "-c", "import sys; sys.path.insert(0, 'tools'); import hw; print(hw.has_cuda(), hw.encoder()[0])"], cwd=ROOT)
        cuda, enc = (r.stdout.split() + ["False", "cpu"])[:2]
        ok("NVIDIA GPU", f"speech model on GPU: {cuda == 'True'}, video encoder: {enc}")
    else:
        ok("NVIDIA GPU", "none found: everything runs on the processor (slower, same result)")

    step(5, "Speech-to-text model (downloaded once, runs on your computer: nothing is uploaded)")
    if a.language:
        cfg["language"] = a.language.lower()
    lang = cfg.setdefault("language", "en")
    if lang != "en":
        print(f"        language: {lang}. This editor was designed and tested in English: other languages should work"
              " but are untested.", flush=True)
    model = "large-v3" if gpu else "large-v3-turbo"  # same choice as tools/hw.py speech_model()
    have = run([VPY, "-c", f"from faster_whisper import WhisperModel; WhisperModel('{model}', device='cpu', "
                           "compute_type='int8', local_files_only=True)"]).returncode == 0
    if have:
        ok("speech model", f"{model} (already downloaded)")
    elif not fix:
        need("speech model", f"{model} not downloaded yet")
    else:
        print(f"        downloading {model} (about {MODEL_GB.get(model, 1):.1f} GB)", flush=True)
        r = download_model(model)
        if r.returncode == 0:
            ok("speech model", model)
        else:
            need("speech model", "download failed:\n" + r.stderr[-800:])

    step(6, "Your folders and settings")
    if a.videos:
        cfg["videos_folder"] = os.path.abspath(os.path.expanduser(a.videos))
    cfg.setdefault("videos_folder", os.path.join(ROOT, "videos"))  # default: inside this folder, never uploaded
    if a.captions:
        cfg["captions"] = a.captions
    cfg.setdefault("captions", "phrase")
    if fix:
        for d in (cfg["videos_folder"], os.path.join(cfg["videos_folder"], "drop"), os.path.join(ROOT, "content")):
            os.makedirs(d, exist_ok=True)
        ensure_content()
        json.dump(cfg, open(CONFIG, "w", encoding="utf-8"), indent=2)
    if os.path.isdir(cfg["videos_folder"]):
        ok("videos folder", cfg["videos_folder"] + "  (new clips go in its drop folder)")
        ok("captions", {"word": "one word at a time", "phrase": "short phrases"}[cfg["captions"]] +
           "  (change any time: python setup.py --captions word|phrase)")
    else:
        need("videos folder", f"{cfg['videos_folder']} doesn't exist")

    step(7, "Self-test: editing a test recording with retakes, with and without a script")
    if a.check or a.skip_test:
        print("        skipped", flush=True)
    elif not any(x[0] == "NEED" for x in status):
        test(cfg)
    return finish()


def test(cfg):
    """tools/selftest.py: a generated recording with a restart, an 'um' and a retake, edited with and without a script,
    each checked against the right answer. Any failure here means the editor isn't working on this computer."""
    code, tail = stream([VPY, os.path.join(ROOT, "tools", "selftest.py")], lambda l: True)
    if code:
        need("self-test", "the editor didn't edit the test recording correctly:\n" + tail[-1500:])
    else:
        ok("self-test", "both test edits correct (videos in " + os.path.join(cfg["videos_folder"], "_selftest-*") + ")")


def finish():
    needs = [s for s in status if s[0] == "NEED"]
    print("\nREADY. Open Claude Code in this folder and say: edit my video"
          "\nOptional: edit from your phone. Connect Google Drive and type /rc in Claude Code (see README:"
          " Edit from your phone)." if not needs else
          f"\n{len(needs)} thing(s) to fix above, then run setup again.")
    return 1 if needs else 0


def ensure_content():
    """Create any of your own notes files that are missing (new install, or a new file in an update). Never overwrites
    one that exists. Returns the names created."""
    os.makedirs(os.path.join(ROOT, "content"), exist_ok=True)
    made = []
    for name, text in TEMPLATES.items():  # your own notes: never overwritten, never uploaded
        p = os.path.join(ROOT, "content", name)
        if not os.path.exists(p):
            if text is None:  # longer templates ship in docs/
                text = open(os.path.join(ROOT, "docs", name.replace(".md", ".template.md")), encoding="utf-8").read()
            open(p, "w", encoding="utf-8").write(text)
            made.append(name)
    return made


TEMPLATES = {
    "log.md": "# Content log\nOne entry per video: what was filmed, the verdict, what changed, what got posted.\n",
    "ideas.md": "# Idea list\nOne idea per line: hook | the payoff (the new, specific thing the viewer learns) | status\n",
    "voice.md": "# How I talk\nRecord yourself answering a few questions, drop the audio in, and ask Claude to fill this in.\n"
                "Scripts get written in this voice.\n",
    "my-rules.md": "# My rules\nYour own style rules and series details. Claude reads this every session; updates never touch it.\n"
                   "Example: series name, day count, start date; words you never say; brands you use.\n",
    "my-bible.md": None,  # from docs/my-bible.template.md: your decisions and open items (docs/editor-bible.md explains)
}

if __name__ == "__main__":
    sys.exit(main())
