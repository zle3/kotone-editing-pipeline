#!/usr/bin/env python3
"""Transcribe audio/video locally with faster-whisper.

Usage: transcribe.py <input> [<input> ...] [--model large-v3] [--out DIR]
Writes <name>.json (segments + word timestamps) and <name>.txt (compact, timestamped).

Each spoken phrase (speech between pauses of 0.4s or more) is transcribed on its own, with no memory of the
phrase before. Whisper's usual long-window pass treats a repeated line as a glitch and drops it, so retakes
went missing, and it stretched word times across pauses. Phrase by phrase, every take is kept and every word
time stays inside its phrase.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw  # noqa: E402  (UTF-8 on Windows, makes the pip-installed CUDA libraries visible)

import subprocess  # noqa: E402
import numpy as np  # noqa: E402

SR = 16000
LEAD, TAIL = 0.6, 0.3  # seconds of audio around a phrase: Whisper drops a first word that starts right at the edge


def load_audio(path):
    # decode any input to 16k mono float32 via ffmpeg (avoids PyAV)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def phrases(audio):
    """(start, end) seconds of each spoken phrase, split at pauses of 0.4s or more (Silero VAD). Threshold 0.3,
    not the default 0.5: a quiet "And last," before a retake was missed at 0.5."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    ts = get_speech_timestamps(audio, VadOptions(threshold=0.3, min_silence_duration_ms=400, speech_pad_ms=0,
                                                 max_speech_duration_s=25))
    return [(t["start"] / SR, t["end"] / SR) for t in ts]


def transcribe_audio(model, audio, lang):
    """Segments [{s, e, text, words: [{w, s, e}]}], one per phrase."""
    out, dur = [], len(audio) / SR
    ph = phrases(audio)
    for k, (s, e) in enumerate(ph):
        prev_end = ph[k - 1][1] if k else 0.0  # never reach back into the phrase before
        a, b = max(prev_end + 0.05, s - LEAD, 0.0), min(dur, e + TAIL)
        segs, _ = model.transcribe(audio[int(a * SR):int(b * SR)], language=lang, word_timestamps=True,
                                   vad_filter=False, condition_on_previous_text=False, beam_size=5)
        words = [{"w": w.word, "s": round(max(a + w.start, s - 0.1), 3), "e": round(min(a + w.end, b), 3)}
                 for sg in segs for w in (sg.words or [])]  # the first word can't swallow the lead-in silence
        if words:
            out.append({"s": words[0]["s"], "e": words[-1]["e"], "text": "".join(w["w"] for w in words).strip(),
                        "words": words})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--model", default=None, help="default: large-v3 on an NVIDIA GPU, large-v3-turbo on CPU")
    ap.add_argument("--out", default=None)
    ap.add_argument("--lang", default=hw.LANG)
    a = ap.parse_args()

    from faster_whisper import WhisperModel
    gpu = hw.has_cuda()
    name = a.model or hw.speech_model(gpu)
    print(f"whisper: {name} on {'cuda' if gpu else 'cpu'}", flush=True)
    model = WhisperModel(name, device="cuda" if gpu else "cpu", compute_type="float16" if gpu else "int8")
    for path in a.inputs:
        out_dir = a.out or os.path.dirname(os.path.abspath(path))
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(os.path.basename(path))[0]
        audio = load_audio(path)
        data = transcribe_audio(model, audio, a.lang)
        with open(os.path.join(out_dir, stem + ".json"), "w", encoding="utf-8") as f:
            json.dump({"duration": round(len(audio) / SR, 3), "segments": data}, f)
        with open(os.path.join(out_dir, stem + ".txt"), "w", encoding="utf-8") as f:
            f.write("".join(f"[{s['s']:7.2f}-{s['e']:7.2f}] {s['text']}\n" for s in data))
        stale = os.path.join(out_dir, stem + ".orig.json")  # align.py's backup of the previous transcript
        if os.path.exists(stale):
            os.remove(stale)
        try:  # snap word starts to real audio onsets so captions don't run early/late around pauses
            import align
            align.align(path, os.path.join(out_dir, stem + ".json"))
        except Exception as e:
            print(f"align skipped: {e}", flush=True)
        print(f"{stem}: {len(data)} phrases, {len(audio) / SR:.1f}s", flush=True)


if __name__ == "__main__":
    main()
