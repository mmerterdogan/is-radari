"""Run one bot round on this computer, without a window. Task Scheduler starts it every 5 minutes.

The token comes from cv/ozel/bot.env (gitignored, written by bot/kur.py), repo access from the user's own `gh`.
"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "cv" / "ozel" / "bot.env"
LOG = ROOT / "cv" / "ozel" / "oto" / "bot.log"
STATE_REPO = "mmerterdogan/is-radari-state"
HIDDEN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0), "stdin": subprocess.DEVNULL}


def main() -> int:
    if not ENV.exists():
        return 0                                 # not set up yet
    values = dict(line.split("=", 1) for line in ENV.read_text(encoding="utf-8").splitlines() if "=" in line)
    try:
        access = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=30, **HIDDEN).stdout.strip()
        r = subprocess.run(["node", str(ROOT / "bot" / "poll.mjs")], capture_output=True, text=True, encoding="utf-8", timeout=120,
                           env={**os.environ, **values, "STATE_PAT": access, "STATE_REPO": STATE_REPO}, **HIDDEN)
        code, text = r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        code, text = 1, type(error).__name__
    LOG.parent.mkdir(parents=True, exist_ok=True)
    old = LOG.read_text(encoding="utf-8").splitlines()[-300:] if LOG.exists() else []
    LOG.write_text("\n".join([*old, f"{datetime.now():%Y-%m-%d %H:%M} [{code}] {text[:300]}"]) + "\n", encoding="utf-8")
    if sys.stdout:
        print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
