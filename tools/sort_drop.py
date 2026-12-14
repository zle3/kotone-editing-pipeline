#!/usr/bin/env python3
"""Sort everything in the drop folder into one folder per video.

  python tools/sort_drop.py                 group by the day each file was recorded: <videos>/2026-12-14/
  python tools/sort_drop.py --into my-video  move everything into <videos>/my-video/
  python tools/sort_drop.py --dry-run        show what would move

Recording date comes from the file itself (video creation time, photo EXIF), else the file's modified time.
Nothing is overwritten: a name that already exists gets a number added.
"""
import argparse, datetime, json, os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw  # noqa: E402

VIDEO = (".mov", ".mp4", ".m4v", ".mkv")
PHOTO = (".jpg", ".jpeg", ".png", ".heic", ".webp")
AUDIO = (".wav", ".m4a", ".mp3")


def recorded(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in VIDEO + AUDIO:
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=creation_time",
                                  "-of", "json", path], capture_output=True, text=True).stdout
            t = json.loads(out or "{}").get("format", {}).get("tags", {}).get("creation_time")
            if t:  # UTC in the file: convert to this computer's local day
                return datetime.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone()
        if ext in PHOTO:
            from PIL import Image
            t = Image.open(path).getexif().get(306)  # DateTime
            if t:
                return datetime.datetime.strptime(t, "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return datetime.datetime.fromtimestamp(os.path.getmtime(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--into")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    drop = os.path.join(hw.MEDIA, "drop")
    files = sorted(f for f in os.listdir(drop) if f.lower().endswith(VIDEO + PHOTO + AUDIO)) if os.path.isdir(drop) else []
    if not files:
        print(f"drop folder is empty: {drop}")
        return
    moved = {}
    for f in files:
        src = os.path.join(drop, f)
        folder = a.into or recorded(src).strftime("%Y-%m-%d")
        dest_dir = os.path.join(hw.MEDIA, folder)
        dest, n = os.path.join(dest_dir, f), 1
        while os.path.exists(dest):
            stem, ext = os.path.splitext(f)
            dest, n = os.path.join(dest_dir, f"{stem}-{n}{ext}"), n + 1
        if not a.dry_run:
            os.makedirs(dest_dir, exist_ok=True)
            shutil.move(src, dest)
        moved.setdefault(folder, []).append(os.path.basename(dest))
    for folder, names in moved.items():
        print(f"{folder}/  ({len(names)}): {', '.join(names)}")
    print("(dry run, nothing moved)" if a.dry_run else f"sorted {len(files)} files")


if __name__ == "__main__":
    main()
