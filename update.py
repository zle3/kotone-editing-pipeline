#!/usr/bin/env python3
"""Check for updates and install them.  python update.py [--check]

Fetches the latest version from GitHub, lists what changed, then updates (fast-forward only) and re-runs
setup --check so new requirements get noticed. Your videos, config.json and content/ are never touched:
they aren't part of the repository.
"""
import os, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def main():
    if git("fetch", "--quiet").returncode:
        sys.exit("couldn't reach GitHub (offline?). Nothing changed.")
    new = git("log", "--format=  - %s", "HEAD..@{u}").stdout.strip()
    if not new:
        print("Up to date.")
        return 0
    print("New since your version:\n" + new)
    if "--check" in sys.argv:
        print("\nRun  python update.py  to install.")
        return 0
    changed = git("status", "--porcelain", "--untracked-files=no").stdout.strip()
    if changed:
        print("\nYou've edited these files that come with the editor, so the update would overwrite them:\n" + changed +
              "\nMove your changes into content/my-rules.md (Claude reads it every session, updates never touch it),"
              "\nthen run update again. To throw your edits away instead:  git checkout -- <file>")
        return 1
    old_reqs = git("rev-parse", "HEAD:requirements.txt").stdout
    r = git("merge", "--ff-only", "@{u}")
    if r.returncode:
        sys.exit("update failed, nothing changed:\n" + r.stderr)
    print("\nUpdated.")
    sys.path.insert(0, ROOT)
    import setup  # noqa: E402  (files of your own that this version expects: created if missing, never overwritten)
    for name in setup.ensure_content():
        print(f"New: content/{name} (yours: never uploaded, updates never touch it)")
    if git("rev-parse", "HEAD:requirements.txt").stdout != old_reqs:
        print("New Python packages needed: installing...")
        return subprocess.call([sys.executable, os.path.join(ROOT, "setup.py"), "--skip-test"])
    return subprocess.call([sys.executable, os.path.join(ROOT, "setup.py"), "--check"])


if __name__ == "__main__":
    sys.exit(main())
