#!/usr/bin/env python3
"""Transcribe audio/video locally with faster-whisper (GPU).

Usage: transcribe.py <input> [<input> ...] [--model large-v3] [--out DIR]
Writes <name>.json (segments + word timestamps) and <name>.txt (compact, timestamped).
"""
import argparse, json, os, sys, glob, site

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw  # noqa: E402  (UTF-8 on Windows, makes the pip-installed CUDA libraries visible)

from faster_whisper import WhisperModel
import wave, numpy as np, subprocess

def load_audio(path):
    # decode any input to 16k mono float32 via ffmpeg (avoids PyAV)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0

ap = argparse.ArgumentParser()
ap.add_argument("inputs", nargs="+")
ap.add_argument("--model", default=None, help="default: large-v3 on NVIDIA GPU, small.en on CPU")
ap.add_argument("--out", default=None)
ap.add_argument("--lang", default=hw.LANG)
a = ap.parse_args()

gpu = hw.has_cuda()
name = a.model or hw.speech_model(gpu)
print(f"whisper: {name} on {'cuda' if gpu else 'cpu'}", flush=True)
model = WhisperModel(name, device="cuda" if gpu else "cpu", compute_type="float16" if gpu else "int8")
for path in a.inputs:
    out_dir = a.out or os.path.dirname(os.path.abspath(path))
    os.makedirs(out_dir, exist_ok=True)
    name = os.path.splitext(os.path.basename(path))[0]
    segs, info = model.transcribe(load_audio(path), language=a.lang, word_timestamps=True,
                                  vad_filter=True, beam_size=5)
    data = []
    lines = []
    for s in segs:
        words = [{"w": w.word, "s": round(w.start, 3), "e": round(w.end, 3)} for w in s.words]
        data.append({"s": round(s.start, 3), "e": round(s.end, 3), "text": s.text.strip(), "words": words})
        lines.append(f"[{s.start:7.2f}-{s.end:7.2f}] {s.text.strip()}")
    with open(os.path.join(out_dir, name + ".json"), "w") as f:
        json.dump({"duration": info.duration, "segments": data}, f)
    with open(os.path.join(out_dir, name + ".txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    try:  # snap word starts to real audio onsets so captions don't run early/late around pauses
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import align
        align.align(path, os.path.join(out_dir, name + ".json"))
    except Exception as e:
        print(f"align skipped: {e}", flush=True)
    print(f"{name}: {len(data)} segments, {info.duration:.1f}s", flush=True)
