# Kotone editor

**The AI editing pipeline behind my daily videos, free.**
You record on your phone. It picks your best takes, cuts the pauses and restarts, adds captions, renders a vertical
video and checks every line before you post.

You talk to it in plain English through **Claude Code** (an AI assistant that runs on your computer). Claude acts as
your editor and director; the tools in this folder do the cutting.

> **This is a template, not a finished product.** It's built around how *I* make videos. Change it, break it, make it
> yours. Every rule, style and default can be edited, and you can ask Claude to change them for you
> ("make the captions yellow", "never add zooms"). Your own rules live in `content\my-rules.md`.

---

## Before you start

| You need | Why |
|---|---|
| **Windows 10 or 11** | Windows only, because I don't own a Mac to test on. |
| **A Claude plan: Pro, Max or higher** | Claude Code needs a paid plan (the free plan doesn't include it). The AI runs on *your* plan; this code is free. No API keys needed. |
| **About 6 GB of free disk space** | Speech-to-text model and video tools. |
| **20 minutes for the first setup** | Mostly downloading. Every step shows its progress. |
| An NVIDIA graphics card (optional) | Makes everything much faster. Without one it still works, just slower. |

**Language:** this was designed and tested in **English**. You can choose another language during setup (for example
Spanish or French). It should work, but results in other languages are **untested**. Tell me how it goes.

---

## Step 1: Install Claude Code (skip if you have it)

1. Press the **Windows key**, type **PowerShell**, and open it.
2. Paste this line and press **Enter**:
   ```powershell
   irm https://claude.ai/install.ps1 | iex
   ```
   <sub>Using Command Prompt instead (no `PS` at the start of the line)? Paste this one:
   `curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd`</sub>
3. **Close PowerShell and open a new one** (the new command only works in a fresh window).
4. Type `claude` and press **Enter**. Your browser opens: sign in with your Claude account, then come back.

Stuck? Anthropic's official guide: https://code.claude.com/docs/en/setup

**Recommended:** also install Git (Claude Code works better with it, and the editor uses it for updates):
```powershell
winget install -e --id Git.Git
```

---

## Step 2: Install the editor

In Claude Code, paste:

> Set this up for me: https://github.com/zle3/kotone-editing-pipeline

Claude downloads it and runs the setup. It **asks before installing anything** and tells you where it's at.
Setup has 7 steps, each one prints its progress:

```
[1/7] Checking your system                      a few seconds
[2/7] Checking ffmpeg and git                   a few seconds (installs them if you say yes)
[3/7] Python packages                           2-5 minutes, about 2 GB with an NVIDIA card
[4/7] Graphics card                             a few seconds
[5/7] Speech-to-text model                      3-10 minutes, shows a progress bar:
        [##########----------] 1.55 / 3.09 GB  (50%)
[6/7] Your folders and settings                 instant
[7/7] Self-test: editing a test recording       1-3 minutes
READY.
```

At the end it runs a self-test: a recording made with the Windows computer voice (no camera needed) that has the
problems real recordings have: a restart, an "um", a reworded retake. It edits it with and without a script and checks
it kept exactly the right takes. If anything is wrong on your computer, you find out now, not on your first real video.

**Then:** close Claude Code, open the new **kotone-editor** folder, click the address bar, type `claude` and press
Enter. Claude only knows the editor's commands when it's opened *inside* that folder.

Prefer to watch setup yourself? Open PowerShell in the editor folder and run `python setup.py`.

---

## Every day

1. **Copy your clips** into the `videos\drop` folder inside the editor folder.
2. Say **"check the drop"**. Clips get sorted into one folder per video and transcribed, and you get a director's
   verdict: what works, what to cut, what to re-record.
3. Say **"edit my video"**. You get the finished video in the video's `export` folder, plus a pass/fail check of
   every line.

### Two ways to record

**With a script** (best results)
Say **"write a script"**, or put your own `script.txt` in the video's folder (one line per sentence you'll say).
Record line by line and retake as often as you like. The editor uses the **last complete take** of each line, and the
captions use your script's exact words.

**Without a script**
Just talk. Restarts, false starts and "um" takes are dropped automatically, then Claude cuts it into a story.

### Other things to say
| Say | What happens |
|---|---|
| "show me the takes for *line*" | Exports every take of one line as short clips, so you can pick by ear |
| "use take 2 for line 5" | Swaps a take without redoing anything else |
| "write a script about *topic*" | A script in your voice, with a delivery note per line |
| "interview me about *topic*" | Claude asks you questions; you answer in one voice memo; it writes the script from your own words |
| "add this to my ideas" | Saves it in `content\ideas.md` |
| "check for updates" | Shows what's new and updates. Your videos, notes and rules are never touched |

---

## How much of your Claude plan it uses

Video never goes to Claude: your computer turns it into words, and only the words go to Claude. That keeps it cheap.
Measured on a real 90-second video (two clips, 68 takes, a 14-line script), with Sonnet, the default model on Pro:

| | Claude work | Time |
|---|---|---|
| **One video, no changes** ("edit my video") | about 0.85 million tokens, about $0.35 at API prices | about 5 minutes |
| **Each change after** ("new title", "swap a take", "smaller captions") | about 0.2-0.4 million tokens | 1-2 minutes |
| **A realistic edit** (the video + 3 changes) | about 2 million tokens, about $0.55 at API prices | about 10 minutes |

Most of those tokens are cheap re-reads of the same conversation, not new text. Anthropic doesn't publish Pro limits
as numbers, and your Claude chats share the same limit, so check for yourself: type **`/status`** in Claude Code
before and after your first video. Larger models (Opus) use your plan faster than Sonnet.

To use less:
- Ask for all your changes in one message ("new title, smaller captions, use take 2 for line 5").
- Start a fresh Claude Code session for each new video (`/clear`): long conversations cost more per message.
- Use a script: script mode needs fewer back-and-forths than cutting a freestyle recording.

---

## Make it yours

- **Your rules:** `content\my-rules.md`, e.g. "always end with 'see you tomorrow'", "captions in yellow". Claude
  follows them over the defaults.
- **Your voice:** `content\voice.md`, how you talk. Send Claude a voice memo of yourself explaining something, and
  ask it to fill this in. Scripts will sound like you.
- **Captions:** one word at a time or short phrases, chosen at setup. Change it any time: say "switch to single-word
  captions" (or run `python setup.py --captions word`). One video only? Say "use word captions for this one".
- **Style:** captions, title box, zooms and end card are all in `projects\<video>\edit.json`. Ask Claude, or edit
  them yourself (every option is listed at the top of `tools\render.py`).
- **Change the code:** it's yours. If an update would overwrite something you changed, it stops and tells you.

---

## Edit from your phone (optional)

Record on your phone, edit from your phone, post from your phone. Your computer does the work at home.

**1. Connect Google Drive so your clips reach the computer**
- Install **Google Drive for desktop** on the computer (`winget install -e --id Google.GoogleDrive`) and sign in.
- Point the editor's videos folder into your Drive, then run setup again:
  `python setup.py --videos "G:\My Drive\Kotone editor"`  (Drive is usually `G:`; check "Google Drive" in File Explorer)
- From your phone, upload clips to `Kotone editor\drop` in the Google Drive app. Finished videos appear in the video's
  `export` folder in Drive, ready to download and post.
- Also connect **Google Drive in Claude** (claude.ai, Settings, Connectors, Google Drive). Claude can then read the
  scripts, notes and ideas you keep in Google Docs. Video files go through Drive for desktop, not the connector.

**2. Turn on Remote Control**
- On the computer, open Claude Code in the editor folder and type **`/rc`**. Scan the QR code with your phone.
- On your phone, the **Claude app** opens the same session (Code tab). Say "check the drop", "edit my video", anything.
- The computer has to stay on and Claude Code has to keep running. Works on Pro and up.
  Details: https://code.claude.com/docs/en/remote-control

---

## Privacy

Everything runs on your computer: speech-to-text, cutting and rendering. Your videos are never uploaded anywhere.
Claude Code sends your **text** conversations and transcripts to Claude (your plan), as with any Claude chat.
`videos\`, `content\` and your settings are excluded from git, so they're never part of an update or a share.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `claude` is "not recognized" | Close the terminal and open a new one. Still broken? https://code.claude.com/docs/en/setup |
| Setup stops with **NEED** | Read the line under it: it says exactly what to run. Then run setup again (it's safe to repeat). |
| Claude doesn't know "edit my video" | Claude Code was opened outside the editor folder. Open it inside the folder. |
| Very slow | No NVIDIA card: expected. A 1-minute video takes a few minutes on the processor. |
| Captions in the wrong language | Run `python setup.py --language es` (your language code). |

---

## Setting this up with Claude Code
*Instructions for Claude, when someone pastes this repository's link.*

Talk to the user in plain words: they're slightly technical, not developers. Ask before each install. Never show raw
errors without saying what they mean and what you'll do.
1. Ask where to put the editor (default `%USERPROFILE%\kotone-editor`). Everything lives in that one folder: tools,
   notes (`content\`) and videos (`videos\`). Ask about another location for videos only if they want them on another
   drive. Ask which language they'll speak in their videos (default English; others work but are untested).
   Ask which captions they want: **one word at a time** (fast, punchy, common on TikTok/Reels) or **short phrases**
   (calmer, easier to read, what the author uses for talking videos). Default: phrases.
   Then `git clone https://github.com/zle3/kotone-editing-pipeline <folder>`.
   No git? Offer `winget install -e --id Git.Git`, then continue in a new terminal.
2. In that folder, run `python setup.py --captions word|phrase` (add `--language <code>` for a language other than English, and
   `--videos "<folder>"` for another videos location). It takes 10-20 minutes the first time: **run it in the
   background and pass on every `[n/7]` step and progress bar line to the user as it appears**, so they always see
   where it's at. Never leave them waiting with no update.
   - `NEED ffmpeg` / `NEED git` / `NEED python`: offer the winget command it shows, then run setup again.
   - Anything else under NEED: explain it, fix it, run setup again. Setup is safe to repeat.
3. When it prints `READY`, tell them where the self-test videos are (so they can watch them), then to open a new Claude Code
   **inside the editor folder** (the editor's commands only load there) and say "edit my video". Remind them it's a
   template: they can ask you to change anything.
4. Then offer the optional phone setup ("Edit from your phone" above): ask if they want to edit remotely. If yes,
   walk them through Google Drive for desktop (offer the winget command, then rerun setup with `--videos` inside
   their Drive folder), connecting Google Drive in claude.ai settings, and typing `/rc` in the editor folder.
   Also tell them how much of their plan a video uses ("How much of your Claude plan it uses" above).

---

## What's inside
- `tools\assemble.py`: splits recordings into takes by sound, matches them to your script (or drops restarts), cuts in silence
- `tools\render.py`: captions, title box, zoom, pop-ups, end card; uses the graphics card when available
- `tools\qa.py`: checks every line of the finished video for clipped words, leftover restarts, doubled lines, dead air, and text or pictures covering each other
- `tools\takes.py`: every take of one line as labelled clips, to pick by ear
- `tools\sort_drop.py`, `tools\transcribe.py`: sorting and speech-to-text (on your computer, nothing uploaded)
- `setup.py`, `update.py`: setup and "check for updates"
- `CLAUDE.md`: how Claude runs the project: commands, director rules, scripts, style, hard rules
- `content\` (created by setup, private, never uploaded): your log, ideas, voice profile and your own rules

## License
Code: MIT (see LICENSE). Fonts in `assets\fonts`: SIL Open Font License (Montserrat, Lora).
Made by [Kotone Digital](https://kotonedigital.com). Not affiliated with Anthropic.
