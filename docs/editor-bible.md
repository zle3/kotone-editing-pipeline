# The Kotone editor bible

**What this is:** the single source of truth for the Kotone editor: what it is, what works today and what is planned,
how it is built, run and updated, its rules, the maintainer's product decisions, and what is open. It is written for
an agent (or a person) with no context. Read it before changing code or defaults.
**Owner of this file:** the maintainer. It ships with the editor and **every update replaces it**: never write your
own decisions here (section 7 says where they go). Any change to the editor updates this file in the same commit
(section 14).
**Started:** 2026-12-18 (Pacific). **Last full review:** 2026-12-18.
**Secrets in this file:** none, ever. No keys, tokens, addresses, personal names or anything from anyone's videos.
This file is public.

How facts are sourced: each fact names its source as a path relative to the editor folder (`tools/render.py`,
`README.md`), a function name, or a measured result with its date. **[unverified]** marks anything not confirmed
from the code or a test run.

---

## 0. Read this first

### The editor in five lines
1. The Kotone editor is a free, MIT-licensed video editing pipeline for short vertical talking videos (Reels, Shorts,
   TikTok, LinkedIn). You record on your phone; it picks takes, cuts pauses and restarts, captions, renders and checks
   every line (`README.md`).
2. You run it by talking to Claude Code in the editor folder ("check the drop", "edit my video"). Claude is the
   director and editor; the Python tools in `tools/` do the cutting (`CLAUDE.md`).
3. Video never leaves the computer: speech-to-text, cutting and rendering are local (faster-whisper, ffmpeg). Only
   text (transcripts, conversation) goes to Claude, on the user's own plan (`README.md`, "Privacy").
4. The flow: `tools/sort_drop.py` -> `tools/transcribe.py` -> `tools/assemble.py` (builds `projects/<video>/edit.json`,
   runs `tools/zones.py`) -> `tools/render.py` (renders, then runs `tools/qa.py`). A video is done only when qa.py
   passes (`CLAUDE.md`).
5. Two layers of rules: this file (the editor's, replaced on update) and the user's own files in `content/`
   (`my-rules.md`, `my-bible.md`, `voice.md`, `ideas.md`, `log.md`), which are never uploaded and never touched by
   updates (section 7).

### Status, live vs planned
**As of 2026-12-18:**

| What | State now | Source |
|---|---|---|
| Released editor (`main`) | **Live**: Windows 10/11, script and no-script modes, word or phrase captions, self-test at setup | `README.md`, git 781d87c |
| Phrase-by-phrase transcription (Silero VAD, large-v3-turbo on CPU) | **On the `port-captions` branch, not released** | `tools/transcribe.py`, `tools/hw.py` |
| Script check (`fix_to_script`) and voice-snapped cut edges (`snap_to_voice`) | **On the `port-captions` branch, not released** | `tools/render.py` |
| qa.py run automatically after every full render | **On the `port-captions` branch, not released** | `tools/render.py` (end of `main`) |
| Caption and framing zones (`tools/zones.py`) | **On the `port-captions` branch, not released** | `tools/zones.py`, `tools/assemble.py` |
| Two-layer bible (`docs/editor-bible.md` + `content/my-bible.md`) | **On the `port-captions` branch, not released** | `setup.py` `ensure_content`, `update.py`, `CLAUDE.md` |
| macOS and Linux | **Not supported.** `tools/selftest.py` can use macOS `say` for testing only | `README.md` "Before you start" |
| Languages other than English | **Works, untested** | `setup.py` step 5 prints so |

### The rules you must never break
1. **Video stays on the computer.** Never upload footage or send frames to any service; Claude reads transcripts and
   small frames only (`README.md` "Privacy", `CLAUDE.md`).
2. **`content/` is the user's and is private.** Never paste it anywhere outside the computer; never commit it; never
   overwrite a file in it (`.gitignore`, `CLAUDE.md` "Hard rules", `setup.py` `ensure_content`).
3. **Never edit this file or any shipped file to record a user's preference.** Preferences go in `content/my-rules.md`,
   decisions in `content/my-bible.md`. An edited shipped file blocks updates (`update.py`).
4. **A video is not done until qa.py passes**, and Claude says plainly what it could not check (`CLAUDE.md`).
5. **Captions match what is said.** Script mode uses the script's words; no-script mode is fixed only by the script
   check's sound-alike rule (section 5).
6. **Blur every screen in shot** (computer, phone, browser tab, URL bar) (`CLAUDE.md` "Hard rules").
7. **Never make it look like an ad**; never show other people's private details without their OK; never republish
   graphics, music or clips without rights (`CLAUDE.md` "Hard rules").
8. **Nothing in the platform UI zones**: no text or pictures below 80% of the height or in the right-hand button
   column from 47% down (section 5).
9. **This repository is public.** No personal names, accounts, machine paths, client details or anyone's footage in
   any committed file, including this one.

### If you are about to change a tool or a default, read sections 5, 6 and 9 first.

---

## 1. Components

| Component | What the user calls it | Path | Runs on |
|---|---|---|---|
| Setup | "set it up", "repair" | `setup.py` | user's computer, once and on repair |
| Updater | "check for updates" | `update.py` | user's computer |
| Claude's instructions | (read automatically) | `CLAUDE.md` | Claude Code in the editor folder |
| Drop sorter | "check the drop" | `tools/sort_drop.py` | local |
| Transcriber | (part of "check the drop") | `tools/transcribe.py`, `tools/align.py` | local, NVIDIA GPU if present |
| Edit builder | "edit my video" | `tools/assemble.py` | local |
| Screen zones | (run by assemble.py) | `tools/zones.py` | local (OpenCV face detection) |
| Renderer | (part of "edit my video") | `tools/render.py` | local ffmpeg, GPU encoder if present |
| Checker | (run by render.py) | `tools/qa.py` | local |
| Take picker | "show me the takes for ..." | `tools/takes.py` | local |
| Self-test | (end of setup) | `tools/selftest.py` | local |
| Shared helpers | n/a | `tools/hw.py` (UTF-8, videos folder, GPU check, speech model choice) | local |
| Project template | n/a | `projects/_template/` | n/a |
| This bible | n/a | `docs/editor-bible.md` | shipped, replaced on update |
| User bible template | n/a | `docs/my-bible.template.md` | copied once to `content/my-bible.md` |

## 2. Where it runs and where data lives

Everything runs on the user's Windows computer, inside one editor folder (default `%USERPROFILE%\kotone-editor`,
`README.md` "Setting this up with Claude Code").

| Data | Where | In git? | Touched by updates? |
|---|---|---|---|
| Code, docs, this bible | editor folder | yes | replaced |
| Settings | `config.json` | no (`.gitignore`) | no |
| User's notes and rules | `content/` | no | never; only missing files are created |
| Clips and renders | `videos/` (or another folder via `python setup.py --videos "<folder>"`, e.g. a Google Drive folder) | no | no |
| Transcripts, reports, zone images, cached clip parts | `work/<video>/` | no | no (old transcripts stay valid, section 8) |
| Edit specs | `projects/<video>/edit.json` | no (only `projects/_template/` ships) | no |
| Python packages | `.venv/` | no | reinstalled when `requirements.txt` changes |
| Speech model | faster-whisper's model cache | no | the first run after an update downloads a new model if the default changed |

Backups: the editor makes none. `content/` and `videos/` are the user's to back up (a Drive-synced videos folder
covers clips and exports, `README.md` "Edit from your phone").

## 3. Build, test, release

For the maintainer and anyone sending a change.
1. Work on a branch, never on `main`.
2. Run the self-test: `python tools/selftest.py` (a synthetic recording with retakes, edited with and without a
   script; exit 0 = pass). Setup runs it too.
3. Edit and render at least one real talking video end to end; qa.py must pass.
4. Test a fresh install and an update from the previous release on a clean Windows machine (`python setup.py`, then
   `python update.py` from an older checkout). Check that `content/` is untouched and `content/my-bible.md` appears.
5. Update this bible in the same commit (section 14). Bump `RENDER_VERSION` in `tools/render.py` whenever cuts or
   captions change, so cached clip parts re-render.
6. Merge to `main`. Users get it with "check for updates": `update.py` fetches, lists the new commit subjects,
   fast-forwards, creates missing `content/` files, then runs `setup.py --check` (or `setup.py --skip-test` when
   `requirements.txt` changed, which installs the new packages).
7. Roll back: users can `git reset --hard <previous commit>` in the editor folder; `content/`, `videos/` and
   `config.json` are not in git, so nothing of theirs changes. Commit subjects are what users see, so write them in
   plain words.

## 4. Operating it

What the user says and what Claude does is in `CLAUDE.md` ("What the owner can say"). The daily loop:
1. Clips go in `videos/drop` (directly, or uploaded from the phone through Google Drive).
2. "check the drop": `sort_drop.py` makes one folder per recording day (or `--into <name>`), `transcribe.py` writes
   `work/<video>/<clip>.json` and `.txt`, Claude reads the `.txt` and gives a director's verdict, logged in
   `content/log.md`.
3. "edit my video": `assemble.py` picks takes (script mode: last complete take per line; no-script mode: restarts
   dropped), runs `zones.py --apply`, writes `projects/<video>/edit.json` and `work/<video>/report.txt`.
4. `render.py projects/<video>/edit.json` renders to `<videos>/<video>/export/` and runs `qa.py`. `--preview` renders
   fast and skips the check; `--no-qa` skips the check on a full render.
5. Claude hands over the export path and what it checked. A FAIL means a clipped word, leftover restart, doubled line,
   dead air, or text/pictures covering each other: fix the cut or placement and render again.

Measured timings (`README.md`, a 90-second video, two clips, 14-line script, Sonnet): about 5 minutes and about 0.85
million tokens for one video; 1-2 minutes per change after. Transcription on CPU with large-v3-turbo runs about 1x
real time, once per clip (`tools/hw.py`); on an NVIDIA GPU much faster.

Do not touch: `content/` (except through the user's requests), `config.json` (except through `setup.py` flags),
anything in `videos/` except the video being worked on.

## 5. Captions and framing

The editor follows one caption guide and one framing guide, both taken from a creator's reel on editing talking
videos and measured on a 1080x1920 frame. `tools/render.py` applies the caption guide; `tools/zones.py` applies the
framing guide automatically when `assemble.py` builds an edit.

### Captions
- **Simple and readable.** A plain, classic font (white Montserrat). No animation: a caption appears, holds,
  and is replaced.
- **2-3 words at a time** (phrase captions, the default). A phrase holds at most 3 words and 22 characters, and breaks
  at a pause longer than 0.35 s (`caption_events` in `tools/render.py`, style `"phrase"`). Single-word captions
  (`"word"`) remain an option chosen at setup or per video.
- **No emoji, no icons, no generated images.** Pop-ups are static real photos or screenshots (blurred where needed),
  only when they show something words can't.
- **Cut dead space.** Pauses are cut to the voice: `snap_to_voice` moves each cut edge to where the voice actually starts
  and stops (3 dB above room tone), so there is no dead air and soft word endings aren't clipped. qa.py checks the
  same cut ranges the render used.
- **Captions say what was said.** In script mode the captions use the script's words. The script check
  (`fix_to_script`) also fixes misheard words in any video with a script: a run of up to 3 words that differs from
  the matching script sentence is replaced only when it sounds alike and the words around it agree, so ad-libs stay
  as spoken. Caption timing always comes from the audio.

### Framing and placement (1080x1920)

| Element | Where | Source |
|---|---|---|
| Eye line | about a third of the way down: 32-37% of the height | `EYE_LINE` in `tools/zones.py` |
| Captions | on the chest, from 51% of the height down (or just under the chin when the face sits lower), 14%-86% of the width | `CAP_TOP`, `SIDE` in `tools/zones.py` |
| Pictures and pop-ups | above the head (about 12-21% of the height) or on the chest below the captions (about 60-77%) | `tools/zones.py` |
| Face (eyes to chin) | no-go: nothing covers it unless the element sets `"overlap": true` | `tools/zones.py`, `tools/render.py` |
| Right-hand button column | nothing at x > 86% from 47% of the height down (like, comment, share buttons) | `tools/zones.py` |
| Bottom | nothing below 80% of the height (username, description, audio line). The reel measures 83%; the editor keeps a margin and uses 80% | `UI_BOT` in `tools/zones.py` |
| All text | inside the 3:4 grid-safe band, 12.5%-87.5% of the height | `SAFE_TOP`, `SAFE_BOT` in `tools/zones.py` |

How it is applied: `assemble.py` runs `python tools/zones.py projects/<video>/edit.json --apply`. zones.py finds the
speaker's face in a few frames per talking clip (OpenCV, cached), writes `caption_margin_v` and `"zones"` into the
spec, and draws `work/<video>/zones.png` (the frame with the zones marked). When the eye line is outside 32-37% it
prints a framing note ("sit back or raise the phone" / "lower the phone or move closer"): Claude passes it on,
because it is fixed by how the video is filmed, not by editing. Close framing moves pop-ups above the eyes and says
so. render.py and qa.py report any title, caption, end card or pop-up that covers the face or another element.

## 6. Rules

Where each rule lives, so it can be checked:

| Rule | Written in |
|---|---|
| Video stays local; only text goes to Claude | `README.md` "Privacy", `CLAUDE.md` |
| `content/`, `videos/`, `config.json` never in git, never touched by updates | `.gitignore`, `update.py` docstring, `setup.py` `ensure_content` |
| The user's rules win over the editor's defaults | `CLAUDE.md` (reads `content/my-rules.md` first) |
| Updates stop if a shipped file was edited | `update.py` (`git status --porcelain`) |
| Updates are fast-forward only | `update.py` (`git merge --ff-only`) |
| A video is done only when qa.py passes | `CLAUDE.md`, `tools/render.py` |
| Captions and framing | section 5; `tools/render.py`, `tools/zones.py` |
| Effect budget: one zoom on the hook, at most one more; 0-2 quiet sound effects; pop-ups only for proof | `CLAUDE.md` "Style" |
| Blur screens; no ad look; others' private details only with their OK; no republished graphics, music or clips | `CLAUDE.md` "Hard rules" |
| One director's verdict per recording: judge the payoff first, cut tangents, re-record when cutting can't fix it | `CLAUDE.md` |
| Scripts: open a loop in the hook and close it at the end; the user's voice; a direction note per line | `CLAUDE.md` "Scripts" |
| Ask before each install; plain words, never raw errors without meaning | `README.md` "Setting this up with Claude Code" |
| No personal or private data in the public repository | this file, rule 9 |

## 7. Your own rules and decisions

There are two layers, and they never mix.

**The editor's layer (this file, `CLAUDE.md`, `README.md`, `tools/`).** Written by the maintainer, shipped with the
editor, replaced by every update. Never edit these files to record your preferences: `update.py` refuses to update
when a shipped file has been edited, and tells you to move the change into `content/my-rules.md`.

**Your layer (`content/`).** Yours alone. Never uploaded, never part of git, never touched by an update (an update only
creates files that are missing).

| File | What goes in it |
|---|---|
| `content/my-bible.md` | Your decisions (dated, in your words, with status), open items, and what you learned from your videos. Created from `docs/my-bible.template.md` |
| `content/my-rules.md` | Lasting style rules and series details ("captions in yellow", "never add zooms"). Claude follows them over the defaults |
| `content/voice.md` | How you talk, so scripts sound like you |
| `content/ideas.md` | Idea list: hook, payoff, status |
| `content/log.md` | One entry per video: what was filmed, the verdict, what changed, what was posted |

Claude reads `my-rules.md`, `voice.md` and `my-bible.md` at the start of every session (`CLAUDE.md`). When you say
"change ...", "always ..." or "never ...", Claude makes the change, adds a dated row to `content/my-bible.md` in your
words, and saves lasting preferences in `content/my-rules.md`. Where your files and this one disagree, yours win.

## 8. New installation vs existing installation

**New installation.** `python setup.py` (or Claude following the README's setup steps) creates `content/` with all
five files, including `content/my-bible.md` from `docs/my-bible.template.md`. Nothing else to do.

**Existing installation.**
- Updated with "check for updates" (`python update.py`): after the update, `update.py` creates `content/my-bible.md`
  if it is missing and prints `New: content/my-bible.md`. Nothing of yours is changed: existing `content/` files,
  `config.json`, `videos/`, `projects/` and `work/` stay as they are.
- Updated with plain `git pull`: `content/my-bible.md` is not created by git. Claude creates it from
  `docs/my-bible.template.md` the first time it reads the project (`CLAUDE.md` says so) and never overwrites one that
  exists. Running `python setup.py` also creates it.
- Transcripts made by the old transcriber in `work/` stay valid and are used as they are. To get the new accuracy for a
  video, delete its `work/<video>/*.json` and transcribe it again ("check the drop" or `tools/transcribe.py`).
- The first transcription after updating downloads the new speech model: about 1.6 GB (large-v3-turbo) on computers
  without an NVIDIA card. Computers with one keep large-v3.
- Cached clip parts re-render once (the render version changed), so the first render after updating is slower.
- New Python package (`opencv-python-headless`, for face detection): `update.py` installs it because
  `requirements.txt` changed.

## 9. Decisions log

Editor (product) decisions only, newest first. A user's own decisions go in their `content/my-bible.md`. A changed
decision is not deleted: its status says what replaced it.

| # | Date (Pacific) | Decision | Why | Status now |
|---|---|---|---|---|
| E10 | 2026-12-18 | Two-layer bible: `docs/editor-bible.md` ships and is replaced on update; `content/my-bible.md` is the user's, created by setup, by update when missing, or by Claude from the template | Editor rules can change with every release without ever touching what a user decided | On branch, not released |
| E9 | 2026-12-18 | Adopt a caption guide and a framing guide (section 5); `tools/zones.py` places everything automatically when an edit is built | Consistent, readable placement on every video without hand-tuning; nothing hidden by the platform's buttons or text | On branch, not released |
| E8 | 2026-12-18 | Bottom limit 80% of the height, not the 83% measured in the reference reel | Margin for platforms and phones that draw more text at the bottom | On branch, not released |
| E7 | 2026-12-18 | Phrase captions: at most 3 words and 22 characters, break at a pause over 0.35 s, no highlight or animation; phrase is the setup default | 2-3 words at a time read calmly; longer phrases wrap or cover the chest | On branch, not released |
| E6 | 2026-12-18 | render.py runs qa.py after every full render; `--no-qa` skips it; previews and variants skip it | Subtitles right on the first render: the check can't be forgotten | On branch, not released |
| E5 | 2026-12-18 | Cut edges snap to the voice (`snap_to_voice`, 3 dB above room tone); qa.py checks the same ranges | Whisper word times run early on soft endings and leave dead air elsewhere | On branch, not released |
| E4 | 2026-12-18 | Script check (`fix_to_script`): misheard runs of up to 3 words are replaced from the script only when they sound alike and neighbours agree; ad-libs kept; timing from audio | Correct captions on the first render without rewriting what was really said | On branch, not released |
| E3 | 2026-12-18 | Default speech model on CPU: large-v3-turbo (was small.en / small); NVIDIA keeps large-v3 | small.en misheard words often enough that captions needed hand fixes; turbo is near large-v3 accuracy at a few times its speed | On branch, not released |
| E2 | 2026-12-18 | Transcribe phrase by phrase: Silero VAD (threshold 0.3, pauses of 0.4 s or more) splits speech; each phrase is transcribed alone with no memory of the previous text | Works on newly shot video with no transcript or script: no carried-over or invented words, word times stay inside their phrase. Threshold 0.3 because a quiet phrase before a retake was missed at 0.5 | On branch, not released |
| E1 | 2026-12-18 | `RENDER_VERSION` bumped to 10 | Cached clip parts must re-render with the new cuts and captions | On branch, not released |

## 10. Agents

- **Claude Code in the user's editor folder** is the director and editor. It follows `CLAUDE.md`, the user's
  `content/` files, then this file. It may edit specs, scripts and the user's `content/` files; it edits code only
  when a rule can't do the job, and tells the user that "check for updates" will then stop on that file.
- **The maintainer's sessions** change the editor itself on branches, run the tests in section 3, update this file in
  the same commit and merge. No agent ever pushes a user's `content/`, `config.json` or footage.

## 11. Glossary

| Term | Meaning |
|---|---|
| drop | `videos/drop`, where new clips go before sorting |
| take | one attempt at a line; script mode keeps the last complete take |
| script mode / no-script mode | edit with a `script.txt` (lines matched to takes) or without (restarts dropped, Claude cuts for story) |
| spec | `projects/<video>/edit.json`, the edit render.py reads; every option is listed at the top of `tools/render.py` |
| phrase captions / word captions | 2-3 words held together / one word at a time (`"caption_style"`) |
| script check | `fix_to_script` in `tools/render.py` |
| voice snap | `snap_to_voice` in `tools/render.py` |
| zones | screen areas for title, face, captions and pop-ups, written into the spec by `tools/zones.py` |
| eye line | height of the speaker's eyes in the frame; target 32-37% |
| grid-safe band | 12.5%-87.5% of the height, where all text stays |
| framing note | zones.py's message that the eye line is off; fixed when filming |
| qa / the check | `tools/qa.py`, pass/fail per piece of the edit |
| VAD | voice activity detection (Silero, through faster-whisper) |
| editor bible / my bible | this file / the user's `content/my-bible.md` |

## 12. Where to find more

| Topic | Path |
|---|---|
| Install, daily use, privacy, troubleshooting | `README.md` |
| What Claude does for each request, director and script rules | `CLAUDE.md` |
| Every spec option | top of `tools/render.py` |
| Setup steps and flags | `setup.py` docstring |
| Zones and framing | `tools/zones.py` docstring |
| What qa.py checks | `tools/qa.py` docstring |
| Your own layer | `docs/my-bible.template.md`, `content/my-bible.md` |

## 13. Open items

### Waiting on the maintainer
- **Release the `port-captions` branch**: commit, test a fresh install and an update on a clean Windows machine,
  merge, and replace "port-captions branch" in the changelog with the commit id.
- Do not commit the stray `tools/render.py.orig` and `tools/qa.py.orig` in the working tree.

### Known problems
- **Setup downloads the old CPU model.** `setup.py` step 5 still picks `small.en` / `small` without an NVIDIA card,
  while `tools/hw.py` now picks `large-v3-turbo`, so a new install downloads both and the first transcription
  downloads 1.6 GB more. The setup intro's "under 1 GB without" an NVIDIA card is then stale. Fix setup to use
  `hw.speech_model` before release.
- Languages other than English are untested.

### Contradictions resolved

| Topic | Sources disagree | Resolution |
|---|---|---|
| Bottom limit | Reference reel 83%; `tools/zones.py` comment quotes 83%, constant `UI_BOT` is 80% | 80% wins (decision E8); the comment records the reel's number |

---

## 14. Keeping this current

**Any change to the editor updates this file in the same commit: the section that changed, plus one changelog row
naming the commit or PR.** A change that needs no section edit still gets a short row. Users never edit this file;
their decisions go in `content/my-bible.md`.

Check before reporting (maintainer): run the bible-guide's `bible-check.sh` on this file with the repository root.

Watched paths: tools/ setup.py update.py CLAUDE.md README.md projects/_template/ requirements.txt
Check from: 2026-12-18

### Changelog

| Date (Pacific) | What changed | By |
|---|---|---|
| 2026-12-18 | port-captions branch: phrase-by-phrase transcription (Silero VAD; large-v3-turbo on CPU, large-v3 on NVIDIA), script check, voice-snapped cut edges, qa.py after every full render (`--no-qa`), phrase captions max 3 words / 22 chars, `tools/zones.py` caption and framing guide, two-layer bible (`content/my-bible.md` from setup, update or Claude). First version of this file (all sections) | maintainer |
