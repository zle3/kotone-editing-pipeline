#!/usr/bin/env python3
"""Render a short-form vertical video from an edit spec (JSON).

Usage: python tools/render.py projects/<video>/edit.json [--preview]

assemble.py writes the spec for you (clips, trims, captions). Everything below is optional and can be added by hand
or by asking Claude ("add a title", "smaller captions"). Times are in seconds of the finished video; anything with
"at_word" is placed on the first time that word or phrase is said (after the previous item).

  "title":            {"text": "Hook for strangers"}        white rounded box at the top for the whole video
  "day": 3, "series_total": 30                              adds a "DAY 3/30" label above the title
  "caption_style":    "phrase" | "word"                     short phrases (default for talking videos) or one word at a time
  "caption_size":     85                                    caption size in percent (100 = default)
  "caption_margin_v": 360                                   caption height from the bottom in pixels (keep them off the mouth)
  "zooms":    [{"at": 0, "type": "push", "dur": 3}]         slow push-in; "at_word" also works; "scale": 1.15 = 15%
  "endcard":  {"text": "follow for part 2", "dur": 2.5, "y": 0.66}   pill near the end ("y" = height, 0-1)
  "inserts":  [{"file": "proof.jpg", "at_word": "screenshot", "dur": 2.5}]
                                                            pop-up picture or clip (path in the editor folder or the
                                                            video folder); "fill": true = full screen;
                                                            "blur": [[x0,y0,x1,y1]] boxes, 0-1 of the picture
  "sfx":      [{"file": "assets/ding.mp3", "at_word": "free", "volume": 0.6}]   sound effect
  "music":    {"file": "assets/bed.mp3", "volume": 0.12}    music under the voice (ducks when you talk); use music
                                                            you have the rights to
  "grade":    "clean" | "warm" | "moody"                    color look for the whole video
  "loudness": -14                                           target loudness (platform standard)
  "overlap": true            (inside "title", "endcard" or one insert) allow it to cover other text or pictures.
                            Without it, overlapping captions/title/end card/pop-ups are reported and qa.py fails.
                            For pop-ups over the title, "title": {..., "hide_during_inserts": true} is usually better.
  "cover_time": 2.0                                         frame used for the cover image; 6 options are also written
                                                            to export/cover_options/

Clips (written by assemble.py):
  {"file": "IMG_0624.MOV", "mode": "talk", "trim": [12.3, 18.9],   source in/out
   "cut": [[14.0, 15.2]],                                   parts to remove inside the trim
   "blur": [[x0, y0, x1, y1]],                              boxes (0-1 of the 9:16 frame) to blur: screens, faces, addresses
   "captions": false,                                       no captions on this clip
   "tail": 2}                                               keep 2s after the last word (an outtake after the goodbye)
  {"file": "city.MOV", "mode": "timelapse", "duration": 5, "text": "1 hour later"}   B-roll sped up to fit
"""
import json, os, re, subprocess, sys, tempfile, shutil, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")
W, H, FPS = 1080, 1920, 30

CAP_STYLE = ("Style: Cap,Montserrat,92,&H00FFFFFF,&H0000E5FF,&H00000000,&H64000000,"
             "-1,0,0,0,100,100,0,0,1,7,3,2,60,60,560,1")
TXT_STYLE = ("Style: Txt,Montserrat,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,"
             "-1,0,0,0,100,100,0,0,1,7,3,2,60,60,420,1")
WORD_STYLE = ("Style: Word,Montserrat,76,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
              "-1,0,0,0,100,100,0,0,1,3,3,2,60,60,640,1")
HOOK_STYLE = ("Style: Hook,Montserrat,84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
              "-1,0,0,0,100,100,0,0,1,6,3,8,70,70,0,1")
QUOTE_STYLE = ("Style: Quote,Montserrat,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,"
               "-1,-1,0,0,100,100,0,0,1,3,4,5,90,90,0,1")
LIST_STYLE = ("Style: List,Montserrat,46,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
              "-1,0,0,0,100,100,0,0,1,4,2,7,90,60,0,1")
SERIF_STYLE = ("Style: Serif,Lora,72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
               "0,0,0,0,100,100,0,0,1,2,3,2,60,60,640,1")
RENDER_VERSION = "10"  # bump to invalidate cached clip parts


def ts(t):
    t = max(t, 0)
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def ass_header(margin_v=None):
    return ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\n\n"
            "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,"
            "BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,"
            "Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n%s\n%s\n%s\n%s\n%s\n%s\n%s\n\n[Events]\n"
            "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n") % (W, H, *[st if margin_v is None or st is TXT_STYLE else ",".join(st.split(",")[:-2] + [str(margin_v), "1"])
                for st in (CAP_STYLE, TXT_STYLE, WORD_STYLE)], HOOK_STYLE, QUOTE_STYLE, LIST_STYLE,
               SERIF_STYLE if margin_v is None else ",".join(SERIF_STYLE.split(",")[:-2] + [str(margin_v), "1"]))


def overlap_check(spec, events, title_png_path, title_hidden, endcard_png, endcard_start, inserts, total, margin_v):
    """Find captions, title, end card and pop-ups that cover each other. Returns a list of plain-English problems.
    An element with "overlap": true is allowed to overlap (intended). Full-screen cutaways ("fill") are background."""
    from PIL import Image, ImageFont
    sec = lambda a: (lambda h, m, x: int(h) * 3600 + int(m) * 60 + float(x))(*a.split(":"))
    styles = {st.split(",")[0].split(": ")[1]: st.split(",") for st in (CAP_STYLE, WORD_STYLE)}
    items = []  # (name, t0, t1, (x0, y0, x1, y1), allowed)
    for e in events:
        if not e.startswith("Dialogue"):
            continue
        f = e.split(",", 9)
        if f[3] not in styles:
            continue
        st = styles[f[3]]
        size = float(st[2])
        m = re.search(r"\\fs(\d+)", f[9])
        size = float(m.group(1)) if m else size
        m = re.search(r"\\fscy(\d+)", f[9])
        size *= float(m.group(1)) / 100 if m else 1
        text = re.sub(r"\{[^}]*\}", "", f[9])
        font = ImageFont.truetype(os.path.join(FONTS, "Montserrat.ttf"), max(int(size), 1))
        lines, room = text.split("\\N"), W - 120
        n = sum(max(1, -(-int(font.getlength(l)) // room)) for l in lines)
        w = min(max(font.getlength(l) for l in lines), room)
        mv = margin_v if margin_v is not None else int(st[-2])
        y1 = H - mv
        items.append(("captions", sec(f[1]), sec(f[2]), ((W - w) / 2, y1 - n * size * 1.25, (W + w) / 2, y1), False))
    if title_png_path:
        tw, th = Image.open(title_png_path).size
        y = H * spec["title"].get("y", 0.135)
        cuts = sorted((h["at"], h["at"] + h.get("dur", 2.5)) for h in title_hidden)
        t0 = 0.0
        for a, b in cuts + [(total, total)]:  # title is up between the hidden windows
            if a > t0:
                items.append(("the title box", t0, a, ((W - tw) / 2, y, (W + tw) / 2, y + th), spec["title"].get("overlap", False)))
            t0 = max(t0, b)
    if endcard_png:
        ew, eh = Image.open(endcard_png).size
        y = H * spec["endcard"].get("y", 0.74)
        items.append(("the end card", endcard_start, total, ((W - ew) / 2, y, (W + ew) / 2, y + eh),
                      spec["endcard"].get("overlap", False)))
    for i in inserts:
        if i.get("fill"):
            continue
        x0, y0, x1, y1 = i.get("box", [0.06, 0.06, 0.94, 0.46])
        items.append((f"pop-up {os.path.basename(str(i.get('file', '')))}", i["at"], i["at"] + i.get("dur", 2.5),
                      (x0 * W, y0 * H, x1 * W, y1 * H), i.get("overlap", False)))
    problems = []
    for k, a in enumerate(items):
        for b in items[k + 1:]:
            if a[0] == b[0] == "captions" or a[4] or b[4]:
                continue
            t0, t1 = max(a[1], b[1]), min(a[2], b[2])
            ra, rb = a[3], b[3]
            if t1 - t0 > 0.05 and min(ra[2], rb[2]) - max(ra[0], rb[0]) > 4 and min(ra[3], rb[3]) - max(ra[1], rb[1]) > 4:
                problems.append(f"{a[0]} and {b[0]} overlap at {t0:.1f}-{t1:.1f}s")
    merged = []  # one line per pair of elements, not one per caption
    for p in problems:
        key = p.split(" overlap")[0]
        if merged and merged[-1][0] == key:
            merged[-1][1] = merged[-1][1].split(" at ")[0] + " at " + merged[-1][1].split(" at ")[1].split("-")[0] + "-" + p.split("-")[-1]
        else:
            merged.append([key, p])
    return [m[1] for m in merged]


def script_lines(spec):
    """Sentences the speaker meant to say, from spec "script" or script.txt / script.md in the clip folder.
    Markdown scripts: the quoted lines are the script (direction notes and headings are skipped)."""
    src = os.path.expandvars(spec.get("source_dir", ""))
    paths = [os.path.expandvars(spec["script"])] if spec.get("script") else \
        [os.path.join(src, n) for n in ("script.txt", "script.md")]
    path = next((p for p in paths if os.path.exists(p)), None)
    if not path:
        return []
    text = open(path, encoding="utf-8").read()
    quoted = re.findall(r'^\s*[\w.]+\.?\s+["\u201c](.+?)["\u201d]\s*$', text, re.M)  # 1. "line"  /  1b. "line"
    body = " ".join(quoted) if quoted else " ".join(l for l in text.splitlines()
                                                     if l.strip() and not l.lstrip().startswith(("#", "*", "-", "|")))
    return [x.strip() for x in re.split(r"(?<=[.?!])\s+", body) if x.strip()]


def _norm_word(w):
    return re.sub(r"[^\w']", "", w.lower())


def fix_to_script(words, lines):
    """Fix misheard words using the script, without touching ad-libs.
    Each phrase is matched to its closest script sentence; a run of up to 3 words that differs from the script
    is replaced only when it sounds alike ("Someone a" -> "Some want a") and the words around it agree.
    New words share the old words' time span, so caption timing still comes from the audio."""
    import difflib
    if not lines:
        return words
    one = [l.split() for l in lines]
    sents = one + [a + b for a, b in zip(one, one[1:])]  # a phrase can run across two script sentences
    out, k = [], 0
    while k < len(words):  # phrases = runs of words without a pause of 0.4s or more
        j = k + 1
        while j < len(words) and words[j]["s"] - words[j - 1]["e"] < 0.4:
            j += 1
        ph = words[k:j]
        k = j
        pn = [_norm_word(w["w"]) for w in ph]
        best, br = None, 0.0
        for sw in sents:  # the sentence (or sentence pair) this phrase is closest to
            sn = [_norm_word(x) for x in sw]
            r = difflib.SequenceMatcher(None, pn, sn, autojunk=False).ratio()
            if r > br:
                best, br = sw, r
        if not best or br < 0.6:
            out += ph
            continue
        sn = [_norm_word(x) for x in best]
        ops = difflib.SequenceMatcher(None, pn, sn, autojunk=False).get_opcodes()
        for n, (tag, i1, i2, j1, j2) in enumerate(ops):
            near = (n > 0 and ops[n - 1][0] == "equal") or (n + 1 < len(ops) and ops[n + 1][0] == "equal")
            heard, meant = " ".join(pn[i1:i2]), " ".join(sn[j1:j2])
            # same word, other form ("asked" vs "ask", "goal" vs "goals"), or one small word for another ("that" vs
            # "the"): the speaker really said it differently, so the audio wins
            small = {"a", "an", "the", "that", "this", "those", "these", "and", "but", "so", "to", "of", "for", "in", "on",
                     "at", "is", "was", "are", "were", "it", "its", "it's", "i", "i'm", "my", "your", "their", "what"}
            form = i2 - i1 == j2 - j1 and all(x[:4] == y[:4] or (x in small and y in small)
                                                for x, y in zip(pn[i1:i2], sn[j1:j2]))
            if (tag == "replace" and i2 - i1 <= 3 and j2 - j1 <= 3 and near and not form and
                    difflib.SequenceMatcher(None, heard, meant).ratio() >= 0.6):
                t0, t1 = ph[i1]["s"], ph[i2 - 1]["e"]
                new = best[j1:j2]
                span = sum(len(x) for x in new) or 1
                t = t0
                for x in new:
                    d = (t1 - t0) * len(x) / span
                    out.append({"w": " " + x.strip('"\u201c\u201d'), "s": round(t, 3), "e": round(t + d, 3)})
                    t += d
                print(f"script fix: \"{' '.join(w['w'].strip() for w in ph[i1:i2])}\" -> \"{' '.join(new)}\"", flush=True)
            else:
                out += ph[i1:i2]
    return out


_WORDS = {}


def transcript_words(work, clip_file, spec):
    """All words of a clip's transcript, with script fixes applied. render.py and qa.py both read words here."""
    path = os.path.join(work, os.path.splitext(os.path.basename(clip_file))[0] + ".json")
    key = (path, os.path.getmtime(path), json.dumps(script_lines(spec)))
    if key not in _WORDS:
        words = []
        for w in (w for s in json.load(open(path, encoding="utf-8"))["segments"] for w in s["words"]):
            if words and w["w"] and not w["w"][0].isspace() and w["s"] - words[-1]["e"] < 0.05:
                # Whisper splits some words ("20" + "-minute", "1" + ".01am"): no leading space = same word
                words[-1] = {**words[-1], "w": words[-1]["w"] + w["w"], "e": w["e"]}
            else:
                words.append(dict(w))
        _WORDS[key] = fix_to_script(words, script_lines(spec))
    return _WORDS[key]


def loudness(path, hop=0.02):
    """Voice level per `hop` seconds, in dB above room tone: (full band, 3 kHz high-pass). The full band finds the voice;
    the high-pass catches "ch", "s", "t" endings that room hum hides in the full band."""
    import numpy as np
    out = []
    for af in ([], ["-af", "highpass=f=3000"]):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, *af, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout
        a = np.frombuffer(raw, np.int16).astype(np.float32)
        n = int(16000 * hop)
        a = a[: len(a) // n * n].reshape(-1, n)
        db = 20 * np.log10(np.sqrt((a * a).mean(1)) + 1)
        out.append(db - np.percentile(db, 10))
    k = min(len(out[0]), len(out[1]))
    return out[0][:k], out[1][:k], hop


def snap_to_voice(ranges, env, t0, t1):
    """Whisper word times run early on soft endings ("client", "from scratch") and leave dead air elsewhere.
    Move each range's edges to where the voice actually starts and stops (unslop rule 3: no dead space),
    searching up to 0.6s past the last word so trailing syllables are kept."""
    import numpy as np
    db, hi_db, hop = env
    thr = 3  # dB above room tone: trailing "s" and "rs" sit only 2-5 dB above it
    out = []
    for k, (s, e) in enumerate(ranges):
        lo = max(t0, out[-1][1] if out else t0, s - 0.2)
        hi = min(t1, ranges[k + 1][0] if k + 1 < len(ranges) else t1, e + 0.6)
        i0, i1 = int(lo / hop), int(hi / hop)
        loud = np.nonzero(db[i0:i1] > thr)[0]
        if len(loud):
            j = i0 + loud[-1] + 1
            stop = min(int(hi / hop), j + int(0.35 / hop))
            hiss = np.nonzero(hi_db[j:stop] > 6)[0]  # a hissy ending ("scratch", "goals"), maybe after a short dip
            j += hiss[-1] + 1 if len(hiss) else 0
            s, e = max(lo, (i0 + loud[0]) * hop - 0.08), min(hi, j * hop + 0.12)
        out.append([s, e])
    return out


def talk_keep(words, clip, dur, env=None):
    """Keep ranges around spoken words; drop gaps longer than max_gap; snap edges to the voice when `env` is given."""
    pre, post = clip.get("pad", [0.1, 0.22])  # breathing room around each kept phrase
    gap = clip.get("max_gap", 0.4)
    t0, t1 = clip.get("trim", [0, dur])
    # "hold_after": {"you": 0.6, "artist": 2.0} keeps a deliberate pause after that word (up to N seconds)
    hold = {"".join(c for c in k.lower() if c.isalnum()): v for k, v in clip.get("hold_after", {}).items()}
    ranges, prev = [], ""
    for w in words:
        if w["e"] < t0 or w["s"] > t1:
            continue
        s, e = max(w["s"] - pre, t0), min(w["e"] + post, t1)
        if ranges and s - ranges[-1][1] <= max(gap, hold.get(prev, 0)):
            ranges[-1][1] = max(ranges[-1][1], e)
        elif ranges and prev in hold:  # pause longer than wanted: keep exactly `hold` seconds of it
            ranges[-1][1] = min(ranges[-1][1] + hold[prev], s)
            ranges.append([s, e])
        else:
            ranges.append([s, e])
        prev = "".join(c for c in w["w"].lower() if c.isalnum())
    if env is not None and not clip.get("exact"):  # "exact": true keeps the trim as written
        ranges = snap_to_voice(ranges, env, t0, t1)
    if ranges and clip.get("tail"):  # keep N seconds after the last word: the outtake tag after the CTA
        ranges[-1][1] = min(t1, ranges[-1][1] + clip["tail"])
    return ranges


def flip_cards(fl, work, timeline, total):
    """Quick photo flip in a held pause: full-frame 9:16 cards (artwork fitted over a blurred copy of itself),
    one every `each` seconds starting just after `at_word`, with an optional SFX on each card."""
    from PIL import Image, ImageFilter
    hit = resolve_inserts([{"file": "flip", "at_word": fl["at_word"]}], timeline, total, quiet=True)
    if not hit:
        return [], []
    w = next(x for x in timeline if abs(x["ns"] - hit[0]["at"]) < 1e-3)
    start, each = w["ne"] + fl.get("gap", 0.1), fl.get("each", 0.35)
    os.makedirs(os.path.join(work, "flip"), exist_ok=True)
    ins, fx = [], []
    for k, f in enumerate(fl["files"]):
        f = os.path.expandvars(f)
        src = f if os.path.isabs(f) else os.path.join(ROOT, f)
        card = os.path.join(work, "flip", f"card{k}.png")
        if not os.path.exists(card) or os.path.getmtime(card) < os.path.getmtime(src):
            im = Image.open(src).convert("RGB")
            bg = im.copy()
            sc = max(W / bg.width, H / bg.height)
            bg = bg.resize((int(bg.width * sc) + 1, int(bg.height * sc) + 1)).filter(ImageFilter.GaussianBlur(40))
            bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
            fit = min(W * 0.9 / im.width, H * 0.7 / im.height)
            im = im.resize((int(im.width * fit), int(im.height * fit)), Image.LANCZOS)
            bg.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
            if fl.get("label"):  # credit pill where the title usually sits (title is hidden during the flip)
                lp = os.path.join(work, "flip", "label.png")
                title_png({"text": fl["label"], "size": 40, "max_width": 0.9}, lp)
                lab = Image.open(lp)
                bg.paste(lab, ((W - lab.width) // 2, int(H * 0.12)), lab)
            bg.save(card)
        at = round(start + k * each, 3)
        ins.append({"file": card, "at": at, "dur": each, "fill": True, "hide_title": True})
        if fl.get("sfx"):
            fx.append({"file": fl["sfx"], "at": at, "volume": fl.get("volume", 0.5)})
    print(f"  flip: {len(ins)} cards at {start:.2f}s, {each}s each", flush=True)
    return ins, fx


def caption_events(words, ranges, offset, style="bold3", max_words=3, max_len=16, sink=None):
    """Map words onto the cut timeline as captions.

    bold3: up to 3 uppercase words, spoken word highlighted yellow.
    word:  one plain white word at a time (talking-head style)."""
    def remap(t):
        acc = 0.0
        for s, e in ranges:
            if t < s:
                return offset + acc
            if t <= e:
                return offset + acc + (t - s)
            acc += e - s
        return offset + acc
    ws = [dict(w, ns=remap(w["s"]), ne=remap(w["e"])) for w in words
          if any(s <= (w["s"] + w["e"]) / 2 <= e for s, e in ranges)]
    if sink is not None:  # words on the final timeline, for word-triggered inserts
        sink.extend(ws)
    if style == "serif":  # calm lowercase serif, two words at a time
        ev = []
        for i in range(0, len(ws), 2):
            pair = ws[i:i + 2]
            end = min(ws[i + 2]["ns"] if i + 2 < len(ws) else pair[-1]["ne"] + 0.4, pair[-1]["ne"] + 0.6)
            txt = " ".join(w["w"].strip().strip(".,!?").lower() for w in pair)
            ev.append(f"Dialogue: 0,{ts(pair[0]['ns'])},{ts(end)},Serif,,0,0,0,,{txt}")
        return ev
    if style in ("word", "word_upper"):
        ev = []
        for i, w in enumerate(ws):
            end = min(ws[i + 1]["ns"] if i + 1 < len(ws) else w["ne"] + 0.4, w["ne"] + 0.5)
            txt = w["w"].strip().strip(".,!?")
            txt = txt.upper() if style == "word_upper" else txt
            ev.append(f"Dialogue: 0,{ts(w['ns'])},{ts(end)},Word,,0,0,0,,{txt}")
        return ev
    if style == "phrase":  # calmer: 2-3 words held together, no highlight (unslop rule 1: 2-3 words at a time)
        chunks, cur = [], []
        weak = {"a", "an", "the", "to", "of", "for", "and", "my", "was", "with", "any", "in", "on", "at", "your"}
        for w in ws:
            txt = " ".join(x["w"].strip() for x in cur + [w])
            if cur and (len(cur) >= 3 or len(txt) > 22 or w["ns"] - cur[-1]["ne"] > 0.35
                        or cur[-1]["w"].strip()[-1:] in ".,?!:"):
                carry = []  # don't end a phrase on "a", "the", "to"...: move it to the next one
                while len(cur) > 1 and cur[-1]["w"].strip().lower() in weak:
                    carry.insert(0, cur.pop())
                chunks.append(cur); cur = carry
            cur.append(w)
        if cur:
            chunks.append(cur)
        ev = []
        for i, c in enumerate(chunks):
            end = chunks[i + 1][0]["ns"] if i + 1 < len(chunks) else c[-1]["ne"] + 0.4
            end = min(end, c[-1]["ne"] + 0.6)
            txt = " ".join(x["w"].strip() for x in c).rstrip(".,!:")
            ev.append(f"Dialogue: 0,{ts(c[0]['ns'])},{ts(end)},Word,,0,0,0,,{{\\fs60}}{txt}")
        return ev
    chunks, cur = [], []
    for w in ws:
        txt = " ".join(x["w"].strip() for x in cur + [w])
        if cur and (len(cur) >= max_words or len(txt) > max_len or w["ns"] - cur[-1]["ne"] > 0.3
                    or cur[-1]["w"].strip()[-1:] in ".,?!"):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    ev = []
    for i, c in enumerate(chunks):
        start = c[0]["ns"]
        end = chunks[i + 1][0]["ns"] if i + 1 < len(chunks) else c[-1]["ne"] + 0.3
        end = min(end, c[-1]["ne"] + 0.6)
        # one event per word so the spoken word turns yellow
        for j, w in enumerate(c):
            ws_ = w["ns"] if j else start
            we_ = c[j + 1]["ns"] if j + 1 < len(c) else end
            parts = []
            for k, x in enumerate(c):
                t = x["w"].strip().upper().rstrip(".,")
                parts.append("{\\c&H00E5FF&}" + t + "{\\c&HFFFFFF&}" if k == j else t)
            ev.append(f"Dialogue: 0,{ts(ws_)},{ts(we_)},Cap,,0,0,0,,{' '.join(parts)}")
    return ev


def blur_chain(label, boxes):
    """Return filter chain applying heavy blur to each normalized box."""
    out, chain = label, []
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        x, y = int(x0 * W) // 2 * 2, int(y0 * H) // 2 * 2
        w, h = int((x1 - x0) * W) // 2 * 2, int((y1 - y0) * H) // 2 * 2
        chain.append(f"[{out}]split[b{label}{i}a][b{label}{i}b];"
                     f"[b{label}{i}b]crop={w}:{h}:{x}:{y},boxblur=40:6[b{label}{i}c];"
                     f"[b{label}{i}a][b{label}{i}c]overlay={x}:{y}[o{label}{i}]")
        out = f"o{label}{i}"
    return ";".join(chain), out


def title_png(cfg, path):
    """Draw a TikTok-style title: black text in a white rounded box, optional tag line under it."""
    from PIL import Image, ImageDraw, ImageFont
    font_path = os.path.join(FONTS, "Montserrat.ttf")

    def font(size, weight):
        f = ImageFont.truetype(font_path, size)
        f.set_variation_by_axes([weight])
        return f
    f = font(cfg.get("size", 56), 650)
    maxw, words = W * cfg.get("max_width", 0.8), cfg["text"].split()

    def wrap(limit):
        out = []
        for wd in words:
            if out and f.getlength(out[-1] + " " + wd) <= limit:
                out[-1] += " " + wd
            else:
                out.append(wd)
        return out
    lines = wrap(maxw)
    n, limit = len(lines), f.getlength(cfg["text"]) / len(lines)
    while len(wrap(limit)) > n:  # shrink width until lines balance without adding a line
        limit += 8
    lines = wrap(limit)
    asc, desc = f.getmetrics()
    lh = asc + desc + 6
    px, py = 34, 22
    bw = int(max(f.getlength(l) for l in lines)) + 2 * px
    bh = lh * len(lines) + 2 * py - 6
    top = 0
    img = Image.new("RGBA", (W, bh + 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if cfg.get("tag"):  # bold series label above the box, e.g. "DAY 1"
        tf = font(cfg.get("tag_size", 96), 850)
        ta, td = tf.getmetrics()
        d.text((W / 2 + 4, 4), cfg["tag"], font=tf, fill=(0, 0, 0, 150), anchor="ma")
        d.text((W / 2, 0), cfg["tag"], font=tf, fill=(255, 255, 255, 255), anchor="ma",
               stroke_width=3, stroke_fill=(0, 0, 0, 255))
        top = ta + td + 14
    x0 = (W - bw) // 2
    d.rounded_rectangle([x0, top, x0 + bw, top + bh], radius=cfg.get("radius", 22), fill=(255, 255, 255, 255))
    for i, l in enumerate(lines):
        d.text((W / 2, top + py + i * lh), l, font=f, fill=(0, 0, 0, 255), anchor="ma")
    img = img.crop(img.getbbox())
    img.save(path)
    return img.size


def resolve_inserts(inserts, timeline, total, quiet=False):
    """Turn {"at_word": "love"} into a time: first match after the previous insert.
    "hold": true keeps an insert up until the next one starts (progressive diagrams)."""
    norm = lambda x: "".join(ch for ch in x.lower() if ch.isalnum() or ch == "'")
    words = [norm(w["w"]) for w in timeline]
    out, after = [], 0.0
    for ins in inserts:
        ins = dict(ins)
        if "at_word" in ins:
            phrase = [norm(x) for x in ins["at_word"].split()]
            hit = next((timeline[i]["ns"] for i in range(len(words) - len(phrase) + 1)
                        if timeline[i]["ns"] >= after and words[i:i + len(phrase)] == phrase), None)
            if hit is None:
                print(f"  insert: '{ins['at_word']}' not found, skipped", flush=True)
                continue
            ins["at"] = round(hit + ins.get("lead", 0), 3)
        after = ins["at"]
        out.append(ins)
    for i, ins in enumerate(out):
        if ins.get("hold"):  # overlap the next stage by 0.12s so there's never a one-frame gap (flash)
            nxt = out[i + 1]["at"] + 0.12 if i + 1 < len(out) else total
            ins["dur"] = round(min(nxt, total) - ins["at"], 3)
        if not quiet:
            print(f"  insert {os.path.basename(ins['file'])} at {ins['at']:.2f}s for {ins.get('dur', 2.5):.2f}s",
                  flush=True)
    return out


def zoom_expr(zooms):
    """zoompan z(t) from zoom events. push = quick ease in then hold, out = ease from zoomed back to 1,
    hard = instant punch-in (emphasis). Times on the final timeline ('it' = input time)."""
    terms = []
    for z in zooms:
        a, d, k = z["at"], z.get("dur", 2.0), z.get("scale", 1.15 if z.get("type") != "hard" else 1.25) - 1
        win = f"between(it,{a:.3f},{a + d:.3f})"
        ramp = z.get("ramp", 0.35)
        if z.get("type") == "hard":
            terms.append(f"{k}*{win}")
        elif z.get("type") == "out":
            terms.append(f"{k}*(1-clip((it-{a:.3f})/{d:.3f},0,1))*{win}")
        else:
            terms.append(f"{k}*clip((it-{a:.3f})/{ramp},0,1)*{win}")
    return "1+" + "+".join(terms) if terms else "1"


def circle_png(src, dst, size=360, ring=8):
    """Crop an image to a circle with a white ring (avatar / section badge)."""
    from PIL import Image, ImageDraw
    im = Image.open(src).convert("RGB")
    sq = min(im.size)
    im = im.crop(((im.width - sq) // 2, (im.height - sq) // 2, (im.width + sq) // 2, (im.height + sq) // 2))
    im = im.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size + 2 * ring, size + 2 * ring), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    d.ellipse([0, 0, size + 2 * ring - 1, size + 2 * ring - 1], fill=(255, 255, 255, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    out.paste(im, (ring, ring), mask)
    out.save(dst)


GRADES = {
    "warm": "eq=contrast=1.06:saturation=1.12:gamma=1.02,"
            "colorbalance=rs=0.05:bs=-0.07:rm=0.06:bm=-0.06:rh=0.05:bh=-0.06",
    "moody": "eq=contrast=1.1:saturation=0.78:brightness=-0.03,"
             "curves=all='0/0.07 0.4/0.34 0.75/0.68 1/0.9',colorbalance=bs=0.05:rs=-0.03:bh=0.02",
    "clean": "eq=contrast=1.05:saturation=1.08:brightness=0.02,unsharp=5:5:0.5:5:5:0",
}


def zoom_chain(cur, bz, zooms, sfx):
    """base_zoom + zoompan filters on label `cur`; returns (chain pieces, new label)."""
    chain = []
    if bz != 1.0:  # static punch-in on the whole video
        chain.append(f"[{cur}]scale={int(W * bz) // 2 * 2}:{int(H * bz) // 2 * 2},crop={W}:{H},setsar=1[bz{sfx}]")
        cur = f"bz{sfx}"
    if zooms:  # zoompan on a 2x upscale keeps slow pushes smooth (sub-pixel steps)
        chain.append(f"[{cur}]scale={W * 2}:{H * 2}:flags=lanczos,"
                     f"zoompan=z='{zoom_expr(zooms)}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={FPS},"
                     f"setsar=1[zm{sfx}]")
        cur = f"zm{sfx}"
    return chain, cur


def behind_png(cfg, path):
    """Big bold white text (Montserrat ExtraBold) on a transparent full-width canvas."""
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(os.path.join(FONTS, "Montserrat.ttf"), cfg["size"])
    f.set_variation_by_axes([900])
    words, lines = cfg["text"].upper().split(), []
    for wd in words:
        if lines and f.getlength(lines[-1] + " " + wd) <= W * 0.92:
            lines[-1] += " " + wd
        else:
            lines.append(wd)
    asc, desc = f.getmetrics()
    lh = asc + desc
    img = Image.new("RGBA", (W, lh * len(lines)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text((W / 2, i * lh), l, font=f, fill=(255, 255, 255, 255), anchor="ma")
    img.save(path)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("ffmpeg failed:\n" + r.stderr[-2000:])


def trial_set(spec_path):
    """Instagram trial reels: render main, a 1.05x zoomed copy, and one copy per alternate title hook."""
    spec = json.load(open(spec_path))
    variants = {"trial_zoom": {"base_zoom": 1.05}, "trial_flip": {"flip": True}, "trial_speed": {"speed": 1.1}}
    for i, hook in enumerate(spec.get("alt_hooks", []), 1):
        variants[f"trial_hook{i}"] = {"title": dict(spec.get("title", {}), text=hook)}
    spec.setdefault("variants", {}).update(variants)
    tmp_spec = os.path.join(ROOT, spec["work_dir"], "trial_spec.json")
    os.makedirs(os.path.dirname(tmp_spec), exist_ok=True)
    json.dump(spec, open(tmp_spec, "w"))
    me = os.path.abspath(__file__)
    subprocess.run([sys.executable, me, tmp_spec], check=True)
    for v in variants:
        subprocess.run([sys.executable, me, tmp_spec, "--variant", v], check=True)


def main():
    spec_path = sys.argv[1]
    if "--trial-set" in sys.argv:
        return trial_set(spec_path)
    preview = "--preview" in sys.argv
    spec = json.load(open(spec_path))
    variant = sys.argv[sys.argv.index("--variant") + 1] if "--variant" in sys.argv else None
    if variant:  # shallow-merge a named variant over the base spec
        spec.update(spec["variants"][variant])
        spec["output"] = spec["output"].replace(".mp4", f"_{variant}.mp4")
    if spec.get("day") and spec.get("title"):  # series label, same spot every video
        spec["title"] = dict(spec["title"])
        spec["title"].setdefault("tag", spec.get("day_format", "DAY {day}/{total}").format(
            day=spec["day"], total=spec.get("series_total", 30)))
    cache = os.path.join(ROOT, spec["work_dir"], "parts")
    os.makedirs(cache, exist_ok=True)
    src = os.path.expandvars(spec["source_dir"])
    spec["output"] = os.path.expandvars(spec["output"])
    work = os.path.join(ROOT, spec["work_dir"])
    tmp = tempfile.mkdtemp(prefix="render_", dir=work)
    enc_name, enc_prev, enc_final, hwdec = hw.encoder()
    venc = (enc_prev if preview else enc_final) + ["-pix_fmt", "yuv420p"]
    print(f"encoder: {enc_name}", flush=True)
    parts, events, t, timeline, bare = [], [], 0.0, [], []
    vf_base = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS}"
    for n, clip in enumerate(spec["clips"]):
        path = os.path.join(src, clip["file"])
        name = os.path.splitext(clip["file"])[0]
        dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                             "-of", "csv=p=0", path]))
        wj = os.path.join(work, name + ".json")  # transcript edits/alignment change the cut, so they bust the cache
        wmt = os.path.getmtime(wj) if clip["mode"] == "talk" and os.path.exists(wj) else 0
        mic = os.path.join(src, name + ".mic.wav")  # synced 32-bit float mic recording (tools/mic_sync.py)
        mic = mic if os.path.exists(mic) and not clip.get("phone_audio") else None
        mmt = os.path.getmtime(mic) if mic else 0
        key = hashlib.sha1(json.dumps([clip, preview, os.path.getmtime(path), wmt, mmt, RENDER_VERSION, enc_name,
                                       script_lines(spec)],  # a script edit changes the captions
                                      sort_keys=True).encode()).hexdigest()[:16]
        part = os.path.join(cache, f"{name}_{key}.mp4")
        inp, off = [*hwdec, "-i", path], 0.0
        if clip["mode"] == "talk" and clip.get("trim") and not mic:  # seek to the trim instead of decoding from 0
            off = max(clip["trim"][0] - 2, 0)  # output starts at 0 = source second `off`; ranges are shifted below
            inp = [*hwdec, "-ss", f"{off:.3f}", "-t", f"{clip['trim'][1] + 2 - off:.3f}", "-i", path]
        if clip["mode"] == "talk":
            words = transcript_words(work, name, spec)
            # "cut": [[s, e], ...] source seconds to drop (a flubbed phrase, a repeated word)
            words = [w for w in words if not any(c0 <= (w["s"] + w["e"]) / 2 <= c1 for c0, c1 in clip.get("cut", []))]
            ranges = talk_keep(words, clip, dur, loudness(mic or path))
            # single-pass select (no per-cut split, no 4K frame buffering)
            expr = "+".join(f"between(t,{s - off:.3f},{e - off:.3f})" for s, e in ranges)
            ain = "0:a"
            if mic:
                ain = f"{inp.count('-i')}:a"
                inp += ["-i", mic]
                print(f"{clip['file']}: audio from {os.path.basename(mic)}", flush=True)
            fc = [f"[0:v]select='{expr}',setpts=N/FRAME_RATE/TB,{vf_base}[vb];"
                  # each kept range gets a 10 ms fade in/out: a hard join in the waveform is an audible pop
                  f"[{ain}]asplit={len(ranges)}" + "".join(f"[as{i}]" for i in range(len(ranges))) + ";" +
                  "".join(f"[as{i}]atrim={s - off:.3f}:{e - off:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.01,"
                          f"afade=t=out:st={max(e - s - 0.01, 0):.3f}:d=0.01[af{i}];" for i, (s, e) in enumerate(ranges)) +
                  "".join(f"[af{i}]" for i in range(len(ranges))) + f"concat=n={len(ranges)}:v=0:a=1[ac]"]
            length = sum(e - s for s, e in ranges)
            if clip.get("captions", True):
                caps = caption_events(words, ranges, t, spec.get("caption_style", "bold3"), sink=timeline)
                pct = spec.get("caption_size", 100)  # caption size in percent of the default
                if pct != 100:
                    caps = [",".join(f[:9] + [f"{{\\fscx{pct}\\fscy{pct}}}" + f[9]]) if e.startswith("Dialogue") else e
                            for e in caps for f in [e.split(",", 9)]]
                events += caps
            else:  # an old render with its own captions and title (callback clip): nothing new on top
                bare.append({"at": t, "dur": sum(e - s for s, e in ranges)})
            print(f"{clip['file']}: {dur:.1f}s -> {length:.1f}s ({len(ranges)} cuts)", flush=True)
        else:  # timelapse: keyframes only, retimed to target duration, silent
            t0, t1 = clip.get("trim", [0, dur])
            length = clip["duration"]
            speed = (t1 - t0) / length
            inp = ["-skip_frame", "nokey", "-ss", str(t0), "-t", str(t1 - t0), "-i", path,
                   "-f", "lavfi", "-t", str(length), "-i", "anullsrc=r=48000:cl=stereo"]
            fc = [f"[0:v]setpts=PTS/{speed:.4f},{vf_base},trim=duration={length}[vb];[1:a]anull[ac]"]
            if clip.get("text"):
                events.append(f"Dialogue: 1,{ts(t + 0.1)},{ts(t + length)},Txt,,0,0,0,,"
                              f"{{\\fad(150,150)}}{clip['text'].upper()}")
            print(f"{clip['file']}: {t1 - t0:.0f}s -> {length}s timelapse ({speed:.0f}x)", flush=True)
        bl, vout = blur_chain("vb", clip.get("blur", []))
        fcs = ";".join(fc) + (";" + bl if bl else "")
        for k, ov in enumerate(clip.get("overlays", [])):
            # looping (gif/video) overlay, optional source crop + green-screen key
            idx = inp.count("-i")
            inp += ["-ignore_loop", "0", "-i", os.path.join(ROOT, ov["file"])] if ov["file"].endswith(".gif") \
                else ["-stream_loop", "-1", "-i", os.path.join(ROOT, ov["file"])]
            cx0, cy0, cx1, cy1 = ov.get("crop", [0, 0, 1, 1])
            ow = int(ov["width"] * W) // 2 * 2
            ox = int(ov["pos"][0] * W - ow / 2)
            key = f",chromakey={ov['key']}:{ov.get('similarity', 0.28)}:0.06,despill=green" if ov.get("key") else ""
            fcs += (f";[{idx}:v]format=yuva420p,trim=start={ov.get('offset', 0)},setpts=PTS-STARTPTS,fps={FPS},"
                    f"crop=iw*{cx1 - cx0}:ih*{cy1 - cy0}:iw*{cx0}:ih*{cy0}{key},scale={ow}:-2,"
                    f"format=yuva420p[ov{k}];"
                    f"[{vout}][ov{k}]overlay=x={ox}:y=H*{ov['pos'][1]}-h/2:shortest=1[vo{k}]")
            vout = f"vo{k}"
        if os.path.exists(part):
            print("  (cached)", flush=True)
        else:
            run(["ffmpeg", "-v", "error", "-y", *inp, "-filter_complex", fcs, "-map", f"[{vout}]",
                 "-map", "[ac]", *venc, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                 part + ".tmp.mp4"])
            os.replace(part + ".tmp.mp4", part)
        parts.append(part)
        t += length

    hk = spec.get("hook_text")
    if hk:  # big hook line, *word* in yellow, first seconds only
        import re as _re
        txt = _re.sub(r"\*(.+?)\*", r"{\\c&H00E5FF&}\1{\\c&HFFFFFF&}", hk["text"])
        events.append(f"Dialogue: 2,{ts(0)},{ts(hk.get('dur', 3))},Hook,,0,0,0,,"
                      f"{{\\pos({W // 2},{int(H * hk.get('y', 0.14))})\\fad(0,200)}}{txt}")
    steps_win = []
    if spec.get("steps"):  # building numbered list, top-left: "Here's the order: 1... 2... 3..."
        st = spec["steps"]
        items = resolve_inserts([dict(i, file="step") for i in st["items"]], timeline, t, quiet=True)
        if items:
            end = st.get("until", t)
            x, y = int(W * st.get("x", 0.08)), int(H * st.get("y", 0.14))
            starts = [items[0]["at"] - 0.3] + [i["at"] for i in items]
            steps_win = [{"at": starts[0], "dur": end - starts[0]}]
            for k, s0 in enumerate(starts):
                s1 = starts[k + 1] if k + 1 < len(starts) else end
                lines = [f"{{\\fs52}}{st.get('title', '')}"] + [f"{n + 1}. {i['text']}" for n, i in enumerate(items[:k])]
                events.append(f"Dialogue: 2,{ts(s0)},{ts(s1)},List,,0,0,0,,{{\\pos({x},{y})}}" + "\\N".join(lines))
    if spec.get("quote_card"):
        q = spec["quote_card"]
        qs = max(t - q.get("dur", 3), 0)
        # captions off while the quote is up
        events = [e for e in events if not (e.split(",")[3] in ("Cap", "Word", "Serif") and
                                            sum(float(x) * m for x, m in zip(e.split(",")[1].split(":"), (3600, 60, 1))) >= qs)]
        by = f"\\N{{\\fs40\\i0}}{q['by']}" if q.get("by") else ""
        events.append(f"Dialogue: 2,{ts(qs)},{ts(t)},Quote,,0,0,0,,{{\\fad(250,0)}}\u201c{q['text']}\u201d{by}")
    flip_ins, flip_fx = flip_cards(spec["flip"], work, timeline, t) if spec.get("flip") else ([], [])
    if flip_ins:  # a caption from the last word must not hang over the art: end it when the flip starts
        fs, fe = flip_ins[0]["at"], flip_ins[-1]["at"] + flip_ins[-1]["dur"]
        sec = lambda x: sum(float(v) * m for v, m in zip(x.split(":"), (3600, 60, 1)))
        out = []
        for e in events:
            f = e.split(",", 3)
            if f[3].split(",")[0] in ("Cap", "Word", "Serif"):
                a, b = sec(f[1]), sec(f[2])
                if fs <= a < fe:
                    continue
                if a < fs < b:
                    e = ",".join([f[0], f[1], ts(fs), f[3]])
            out.append(e)
        events = out
    ass = os.path.join(tmp, "captions.ass")
    open(ass, "w").write(ass_header(spec.get("caption_margin_v")) + "\n".join(events) + "\n")
    shutil.copy(ass, os.path.join(work, "captions.ass"))
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    out = spec["output"].replace(".mp4", "_preview.mp4") if preview else spec["output"]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    inputs, chain, cur = ["-f", "concat", "-safe", "0", "-i", lst], [], "0:v"
    zooms = resolve_inserts([dict(z, file="zoom") for z in spec.get("zooms", [])], timeline, t, quiet=True)
    zc, cur = zoom_chain("0:v", spec.get("base_zoom", 1.0), zooms, "")
    chain += zc
    if spec.get("flip"):  # mirror footage only; text and graphics stay readable (not combined with behind_text)
        chain.append(f"[{cur}]hflip[fl]")
        cur = "fl"
    if spec.get("grade") or spec.get("vignette"):  # whole-video look, before graphics so they keep true colors
        gf = ([GRADES[spec["grade"]]] if spec.get("grade") else []) + (["vignette=PI/4"] if spec.get("vignette") else [])
        chain.append(f"[{cur}]{','.join(gf)}[gr]")
        cur = "gr"
    bt = spec.get("behind_text")
    if bt:  # big text between the background and the person (segmentation mask from just this window)
        bts = resolve_inserts([dict(bt, file="behind")], timeline, t, quiet=True)
        if bts:
            at, d = bts[0]["at"], bt.get("dur", 3)
            d = min(d, t - at)
            mask = os.path.join(tmp, "mask.mp4")
            win = os.path.join(tmp, "win.mp4")
            zc2, zl = zoom_chain("v0", spec.get("base_zoom", 1.0), zooms, "w")
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", "-t", f"{d:.3f}", "-f", "concat", "-safe", "0",
                 "-i", lst, "-filter_complex",
                 f"[0:v]setpts=PTS-STARTPTS+{at:.3f}/TB[v0];" + ";".join(zc2) +
                 f";[{zl}]setpts=PTS-STARTPTS[o]", "-map", "[o]", "-an",
                 "-c:v", "libx264", "-crf", "14", "-preset", "veryfast", "-pix_fmt", "yuv420p", win])
            venv_py = hw.VENV_PY
            r = subprocess.run([venv_py, os.path.join(ROOT, "tools", "segment.py"), win, mask],
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit("behind_text: not included in this version (needs tools/segment.py and mediapipe):\n" + r.stderr[-1500:])
            tpng = os.path.join(tmp, "behind.png")
            behind_png({"text": bt["text"], "size": bt.get("size", 230)}, tpng)
            inputs += ["-loop", "1", "-t", f"{t:.3f}", "-i", tpng, "-i", mask]
            ti, mi = inputs.count("-i") - 2, inputs.count("-i") - 1
            chain.append(f"[{cur}]split[bt_a][bt_b];[bt_b]trim=start={at:.3f}:end={at + d:.3f},setpts=PTS-STARTPTS,"
                         f"format=yuv420p[bt_w];[{mi}:v]format=gray[bt_m];[bt_w][bt_m]alphamerge,"
                         f"setpts=PTS+{at:.3f}/TB[bt_fg]")
            chain.append(f"[bt_a][{ti}:v]overlay=x=(W-w)/2:y=H*{bt.get('y', 0.22)}:shortest=1:"
                         f"enable='between(t,{at:.3f},{at + d:.3f})'[bt_t]")
            chain.append(f"[bt_t][bt_fg]overlay=0:0:eof_action=pass:enable='between(t,{at:.3f},{at + d:.3f})'[bt]")
            cur = "bt"
    wp = spec.get("wipe")
    if wp:  # before/after slider: "after" revealed left to right behind a white divider
        wps = resolve_inserts([dict(wp, file=wp["after"])], timeline, t, quiet=True)
        if wps:
            at, d = wps[0]["at"], wp.get("dur", 3)
            ids = []
            for side in ("before", "after"):
                f = wp[side]
                if not os.path.isabs(f):
                    f = os.path.join(ROOT, f) if os.path.exists(os.path.join(ROOT, f)) else os.path.join(src, f)
                inputs += (["-loop", "1", "-t", str(d), "-i", f] if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
                           else [*hwdec, "-t", str(d), "-i", f])
                ids.append(inputs.count("-i") - 1)
            chain.append(f"[{ids[0]}:v]{vf_base},trim=duration={d},setpts=PTS-STARTPTS,format=yuv420p[wb];"
                         f"[{ids[1]}:v]{vf_base},trim=duration={d},setpts=PTS-STARTPTS,format=yuv420p[wa];"
                         f"[wb][wa]blend=all_expr='if(lt(X,W*clip(T/{d},0,1)),B,A)'[wm];"
                         f"color=c=white:s=8x{H}:r={FPS}:d={d},format=yuv420p[wl];"
                         f"[wm][wl]overlay=x='W*clip(t/{d},0,1)-4':y=0:shortest=1,"
                         f"setpts=PTS+{at:.3f}/TB[wp]")
            chain.append(f"[{cur}][wp]overlay=0:0:eof_action=pass:enable='between(t,{at:.3f},{at + d:.3f})'[wpo]")
            cur = "wpo"
    # cutaways = full-frame B-roll over the voice (inserts with fill); source clips resolve from source_dir
    inserts = (resolve_inserts(spec.get("inserts", []), timeline, t) +
               resolve_inserts([dict(c, fill=True) for c in spec.get("cutaways", [])], timeline, t) + flip_ins)
    inserts.sort(key=lambda i: i["at"])
    for k, ins in enumerate(inserts):
        # timed pop-up (image or clip) fitted into a box, default top half: Jun Yuh style
        at, d = ins["at"], ins.get("dur", 2.5)
        x0, y0, x1, y1 = ins.get("box", [0.06, 0.06, 0.94, 0.46])
        bw, bh = int((x1 - x0) * W) // 2 * 2, int((y1 - y0) * H) // 2 * 2
        f = ins["file"]
        if not os.path.isabs(f):
            f = os.path.join(ROOT, f) if os.path.exists(os.path.join(ROOT, f)) else os.path.join(src, f)
        img = f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        if img and ins.get("circle"):
            cf = os.path.join(tmp, f"circle{k}.png")
            circle_png(f, cf)
            f = cf
        inputs += (["-loop", "1", "-t", str(d), "-i", f] if img
                   else [*hwdec, "-ss", str(ins.get("from", 0)), "-t", str(d), "-i", f])
        idx = inputs.count("-i") - 1
        if ins.get("fill"):  # full-frame cutaway: cover the frame, optional blur boxes
            chain.append(f"[{idx}:v]{vf_base},setpts=PTS-STARTPTS+{at}/TB[cw{k}]")
            bl, bout = blur_chain(f"cw{k}", ins.get("blur", []))
            if bl:
                chain.append(bl)
            chain.append(f"[{cur}][{bout}]overlay=0:0:eof_action=pass:enable='between(t,{at},{at + d})'[ci{k}]")
        else:
            chain.append(f"[{idx}:v]scale={bw}:{bh}:force_original_aspect_ratio=decrease,fps={FPS},"
                         f"format=yuva420p,setpts=PTS-STARTPTS+{at}/TB[in{k}];"
                         f"[{cur}][in{k}]overlay=x={int(x0 * W)}+({bw}-w)/2:y={int(y0 * H)}+({bh}-h)/2:"
                         f"eof_action=pass:enable='between(t,{at},{at + d})'[ci{k}]")
        cur = f"ci{k}"
    quote = spec.get("quote_card")
    if quote:  # last seconds in black and white, quote text added in the ASS below
        qs = max(t - quote.get("dur", 3), 0)
        chain.append(f"[{cur}]hue=s=0:enable='gte(t,{qs:.2f})'[bw]")
        cur = "bw"
    chain.append(f"[{cur}]subtitles='{hw.ffmpeg_path(ass)}':fontsdir='{hw.ffmpeg_path(FONTS)}'[s]")
    cur = "s"
    chapters = resolve_inserts([dict(c, file="chapter") for c in spec.get("chapters", [])], timeline, t, quiet=True)
    for k, ch in enumerate(chapters):  # "Part 1: ..." white label, up until the next chapter
        end = chapters[k + 1]["at"] if k + 1 < len(chapters) else t
        ch["dur"] = end - ch["at"]
        cpng = os.path.join(tmp, f"chapter{k}.png")
        title_png({"text": ch["text"], "size": ch.get("size", 46), "max_width": 0.9,
                   **({"tag": spec["chapter_header"], "tag_size": 64} if spec.get("chapter_header") else {})}, cpng)
        inputs += ["-loop", "1", "-i", cpng]
        chain.append(f"[{cur}][{inputs.count('-i') - 1}:v]overlay=x=(W-w)/2:y=H*{spec.get('chapter_y', 0.135)}:"
                     f"shortest=1:enable='between(t,{ch['at']:.2f},{end:.2f})'[ch{k}]")
        cur = f"ch{k}"
    png = None
    if spec.get("title"):
        png = os.path.join(tmp, "title.png")
        title_png(spec["title"], png)
        inputs += ["-loop", "1", "-i", png]
        hide = ""
        hidden = (chapters + steps_win + bare + [i for i in inserts if i.get("hide_title")] +
                  ([i for i in inserts if not i.get("fill")] if spec["title"].get("hide_during_inserts") else []))
        if hidden:  # diagram or chapter label takes the top while it's up
            hide = ":enable='not(" + "+".join(f"between(t,{i['at']},{i['at'] + i.get('dur', 2.5)})"
                                              for i in hidden) + ")'"
        chain.append(f"[{cur}][{inputs.count('-i') - 1}:v]overlay=x=(W-w)/2:"
                     f"y=H*{spec['title'].get('y', 0.135)}:shortest=1{hide}[ti]")
        cur = "ti"
    if spec.get("endcard"):  # white pill near the bottom for the last seconds, e.g. "follow for Day 3"
        ec = spec["endcard"]
        epng = os.path.join(tmp, "endcard.png")
        title_png({"text": ec["text"], "size": ec.get("size", 50), "radius": 40}, epng)
        inputs += ["-loop", "1", "-i", epng]
        st = max(t - ec.get("dur", 3), 0)
        chain.append(f"[{cur}][{inputs.count('-i') - 1}:v]overlay=x=(W-w)/2:y=H*{ec.get('y', 0.74)}:"
                     f"shortest=1:enable='gte(t,{st:.2f})'[ec]")
        cur = "ec"
    problems = overlap_check(spec, events, png if spec.get("title") else None, hidden if spec.get("title") else [],
                             epng if spec.get("endcard") else None, st if spec.get("endcard") else 0,
                             inserts, t, spec.get("caption_margin_v"))
    json.dump(problems, open(os.path.join(work, "overlaps.json"), "w"))
    for p in problems:
        print("OVERLAP: " + p + '  (move one, or add "overlap": true to it if intended)', flush=True)
    spd = spec.get("speed", 1.0)
    chain.append(f"[{cur}]setpts=PTS/{spd}[v]" if spd != 1.0 else f"[{cur}]null[v]")
    # audio: voice + optional royalty-free music bed (ducked under voice) + timed sound effects
    amix, acur = [], "0:a"
    lufs = spec.get("loudness", -14)  # platforms play at about -14 LUFS; quiet mics (lav) need a big lift
    if lufs:  # two-pass loudnorm on the voice, before music/SFX so their volumes stay relative to it
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-f", "concat", "-safe", "0", "-i", lst, "-vn",
                            "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True)
        m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
        chain.append(f"[0:a]loudnorm=I={lufs}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                     f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
                     f"linear=true,aresample=48000[ln]")
        acur = "ln"
    if spec.get("music"):
        mu = spec["music"]
        inputs += ["-stream_loop", "-1", "-i", os.path.join(ROOT, mu["file"])]
        mi = inputs.count("-i") - 1
        chain.append(f"[{mi}:a]volume={mu.get('volume', 0.12)},aformat=sample_rates=48000:channel_layouts=stereo[mu]")
        if mu.get("duck", True):
            chain.append(f"[{acur}]asplit[vo][sc];[mu][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[mud]")
            acur, amix = "vo", ["mud"]
        else:
            amix = ["mu"]
    sfx = resolve_inserts([dict(x, file=x["file"]) for x in spec.get("sfx", [])], timeline, t) if spec.get("sfx") else []
    sfx = sorted(sfx + flip_fx, key=lambda x: x["at"])
    for k, fx in enumerate(sfx):
        inputs += ["-i", os.path.join(ROOT, fx["file"])]
        fi = inputs.count("-i") - 1
        ms = int(fx["at"] * 1000)
        chain.append(f"[{fi}:a]volume={fx.get('volume', 0.6)},aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"adelay={ms}|{ms}[fx{k}]")
        amix.append(f"fx{k}")
    if amix:
        chain.append(f"[{acur}]" + "".join(f"[{x}]" for x in amix) +
                     f"amix=inputs={len(amix) + 1}:duration=first:normalize=0[a]")
        amap = "[a]"
    else:
        amap = f"[{acur}]" if acur != "0:a" else "0:a"
    if spd != 1.0:  # trial variant: faster playback, pitch kept by atempo
        chain.append(f"[{amap.strip('[]')}]atempo={spd}[as]")
        amap, t = "[as]", t / spd
    fc = ";".join(chain)
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", fc, "-map", "[v]", "-map", amap,
         *venc, "-c:a", "aac", "-b:a", "192k", "-t", f"{t:.3f}", "-movflags", "+faststart", out])
    cover = out.replace(".mp4", "_cover.jpg")  # clean frame + title, no captions
    cin = ["-f", "concat", "-safe", "0", "-i", lst]
    # cover candidates: pauses between words, not under a diagram/flip/insert, spread at least 3s apart
    busy = [(i["at"], i["at"] + i.get("dur", 2.5)) for i in inserts]
    cands = sorted(((timeline[i + 1]["ns"] - timeline[i]["ne"], (timeline[i]["ne"] + timeline[i + 1]["ns"]) / 2)
                    for i in range(len(timeline) - 1)), reverse=True)
    picks = []
    for g, m in cands:
        if g < 0.12 or m < 1.0 or any(a - 0.2 <= m <= b + 0.2 for a, b in busy):
            continue
        if all(abs(m - p) >= 3 for _, p in picks):
            picks.append((g, m))
        if len(picks) == 10:
            break
    ct = spec.get("cover_time", picks[0][1] if picks else 1.0)
    cfc = f"[0:v]trim=start={ct},setpts=PTS-STARTPTS[v]"  # frame-accurate (input -ss snaps to keyframes)
    if spec.get("title"):
        cin += ["-i", png]
        cfc = (f"[0:v]trim=start={ct},setpts=PTS-STARTPTS[f];"
               f"[f][1:v]overlay=x=(W-w)/2:y=H*{spec['title'].get('y', 0.135)}[v]")
    run(["ffmpeg", "-v", "error", "-y", *cin, "-filter_complex", cfc, "-map", "[v]",
         "-frames:v", "1", "-q:v", "2", cover])
    # cover options: frames from the longest pauses between words (mouth closed, relaxed face)
    gaps = picks
    odir = os.path.join(os.path.dirname(out), "cover_options")
    shutil.rmtree(odir, ignore_errors=True)
    os.makedirs(odir, exist_ok=True)
    for _, m in sorted(gaps, key=lambda g: g[1]):
        f = os.path.join(odir, f"cover_{m:05.2f}s.jpg")
        run(["ffmpeg", "-v", "error", "-y", *cin, "-filter_complex", cfc.replace(f"trim=start={ct}", f"trim=start={m:.2f}"),
             "-map", "[v]", "-frames:v", "1", "-q:v", "2", f])
    if spec.get("cover_image"):  # owner-picked cover wins over the generated one
        shutil.copy(os.path.expandvars(spec["cover_image"]), cover)
    shutil.rmtree(tmp)
    print(f"done: {out} ({t:.1f}s)\ncover: {cover}\ncover options (set cover_time to the seconds in the name): {odir}")
    # the caption check runs on every full render: a video isn't finished until every line passes (--no-qa skips it)
    if not preview and not variant and "--no-qa" not in sys.argv:
        print("\nchecking captions against the finished audio (tools/qa.py)...", flush=True)
        project = os.path.basename(os.path.dirname(os.path.abspath(spec_path)))
        sys.exit(subprocess.call([sys.executable, os.path.join(ROOT, "tools", "qa.py"), project]))


if __name__ == "__main__":
    main()
