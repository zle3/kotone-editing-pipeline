"""Shared setup for every tool: UTF-8 text on Windows, the videos folder from config.json, the GPU check.
Import it first in every tool."""
import functools, json, os, platform, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Windows Python before 3.15 reads and writes text files in the local code page: captions with emoji or accents break.
# Re-run the same command in UTF-8 mode (a child process, so the caller still gets the output and exit code).
if os.name == "nt" and not sys.flags.utf8_mode and __name__ != "__main__":
    sys.exit(subprocess.call([sys.executable, "-X", "utf8", *sys.orig_argv[1:]]))  # keeps -c code and options

# NVIDIA libraries installed by pip (nvidia-cublas-cu12, nvidia-cudnn-cu12) must be findable by the speech model
def _cuda_libs():
    import glob, site
    dirs = []
    for sp in site.getsitepackages():
        dirs += glob.glob(os.path.join(sp, "nvidia", "*", "bin" if os.name == "nt" else "lib"))
    return dirs


if os.name == "nt":
    for _d in _cuda_libs():
        os.add_dll_directory(_d)
        os.environ["PATH"] = _d + os.pathsep + os.environ.get("PATH", "")
elif _cuda_libs() and os.environ.get("_KOTONE_LIBS") != "1" and __name__ != "__main__":
    # Linux reads LD_LIBRARY_PATH only at start: run the same command again with it set
    os.environ["_KOTONE_LIBS"] = "1"
    os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(_cuda_libs() + [os.environ.get("LD_LIBRARY_PATH", "")])
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])

CONFIG_PATH = os.path.join(ROOT, "config.json")  # written by setup.py, never committed
CONFIG = json.load(open(CONFIG_PATH, encoding="utf-8")) if os.path.exists(CONFIG_PATH) else {}
# where the raw clips and finished videos live: one folder per video inside it
MEDIA = os.environ.setdefault("KOTONE_MEDIA", CONFIG.get("videos_folder") or os.path.join(ROOT, "videos"))
LANG = CONFIG.get("language", "en")  # designed and tested in English; other languages work but are untested


def speech_model(gpu):
    # turbo on CPU: near large-v3 accuracy at a few times the speed. small.en misheard words often enough that
    # captions needed hand fixes. About 1x real time on a laptop CPU, once per clip.
    return "large-v3" if gpu else "large-v3-turbo"


VENV_PY = os.path.join(ROOT, ".venv", "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")


def ffmpeg_path(p):
    """A file path written inside an ffmpeg filter (subtitles=, fontfile=): forward slashes, escaped drive colon."""
    return p.replace("\\", "/").replace(":", "\\:")


def _encoder_works(enc):
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                        "-c:v", enc, "-f", "null", "-"], capture_output=True)
    return r.returncode == 0


@functools.lru_cache(None)
def encoder():
    """Return (name, ffmpeg video args for preview quality, args for final quality, decode args)."""
    force_cpu = os.environ.get("KOTONE_FORCE_CPU") == "1"  # test the no-GPU path on any machine
    if not force_cpu and _encoder_works("h264_nvenc"):
        base = ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-b:v", "0"]
        return "nvenc", base + ["-cq", "28"], base + ["-cq", "19"], ["-hwaccel", "cuda"]
    if not force_cpu and platform.system() == "Darwin" and _encoder_works("h264_videotoolbox"):
        base = ["-c:v", "h264_videotoolbox"]
        return "videotoolbox", base + ["-q:v", "50"], base + ["-q:v", "70"], ["-hwaccel", "videotoolbox"]
    if not force_cpu and _encoder_works("h264_qsv"):
        base = ["-c:v", "h264_qsv", "-preset", "medium"]
        return "qsv", base + ["-global_quality", "28"], base + ["-global_quality", "20"], []
    base = ["-c:v", "libx264", "-preset", "veryfast"]
    return "cpu", base + ["-crf", "26"], base + ["-crf", "19"], []


@functools.lru_cache(None)
def has_cuda():
    if os.environ.get("KOTONE_FORCE_CPU") == "1":
        return False
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False
