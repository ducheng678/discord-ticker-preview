"""Runs the bot for one GitHub Actions session, inside a daily time window.

  python deploy/gha_session.py check   -> writes run=true/false to $GITHUB_OUTPUT
  python deploy/gha_session.py run     -> runs bot.py until the session or the day ends,
                                          then writes continue=true/false to $GITHUB_OUTPUT

GitHub stops any job after 6 hours, so each session stops the bot cleanly after
MAX_SESSION_MINUTES and asks the workflow to queue the next one (continue=true).
At the end of the window it stops and queues nothing (continue=false).

Settings (environment variables, set as GitHub repository variables):
  BOT_TIMEZONE         IANA name, e.g. America/Chicago        (default America/Chicago)
  BOT_DAY_START        HH:MM, local time                       (default 08:00)
  BOT_DAY_END          HH:MM, local time; 24:00 = midnight     (default 22:00)
  MAX_SESSION_MINUTES  how long one session runs               (default 345)

Uses only the standard library, so `check` runs before any pip install.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.environ.get("BOT_TIMEZONE") or "America/Chicago")
DAY_START = os.environ.get("BOT_DAY_START") or "08:00"
DAY_END = os.environ.get("BOT_DAY_END") or "22:00"
MAX_SESSION = timedelta(minutes=float(os.environ.get("MAX_SESSION_MINUTES") or "345"))
MAX_RESTARTS = 5  # crash loop guard: e.g. a wrong token shouldn't burn hours of minutes


def _minutes(hhmm: str) -> int:
    h, m = hhmm.strip().split(":")
    return int(h) * 60 + int(m)


def window_end(now: datetime) -> datetime | None:
    """End of the window `now` is in, or None if `now` is outside the window."""
    start, end = _minutes(DAY_START), _minutes(DAY_END)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cur = now.hour * 60 + now.minute
    if start < end:  # e.g. 08:00-22:00
        if start <= cur < end:
            return midnight + timedelta(minutes=end)
        return None
    # window crosses midnight, e.g. 20:00-02:00
    if cur >= start:
        return midnight + timedelta(days=1, minutes=end)
    if cur < end:
        return midnight + timedelta(minutes=end)
    return None


def _output(**values: str) -> None:
    for k, v in values.items():
        print(f"{k}={v}")
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            for k, v in values.items():
                f.write(f"{k}={v}\n")


def _stop(proc: subprocess.Popen) -> None:
    """Ctrl+C the bot so it disconnects from Discord cleanly; kill it if it hangs."""
    if proc.poll() is not None:
        return
    proc.send_signal(signal.SIGINT if os.name != "nt" else signal.CTRL_C_EVENT)
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def check() -> int:
    now = datetime.now(TZ)
    end = window_end(now)
    print(f"Now {now:%Y-%m-%d %H:%M %Z}; window {DAY_START}-{DAY_END} {TZ.key}")
    _output(run="true" if end else "false")
    return 0


def run() -> int:
    now = datetime.now(TZ)
    end = window_end(now)
    if not end:
        print("Outside the daily window: nothing to do.")
        _output(**{"continue": "false"})
        return 0

    session_end = now + MAX_SESSION
    deadline = min(end, session_end)
    more_after = session_end < end  # window continues after this session
    print(f"Running the bot until {deadline:%H:%M %Z}"
          + (" (then handing over to the next session)" if more_after else " (end of day)"))

    bot = os.environ.get("BOT_SCRIPT") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot.py")
    restarts = 0
    while True:
        proc = subprocess.Popen([sys.executable, "-u", bot])
        while proc.poll() is None and datetime.now(TZ) < deadline:
            time.sleep(5)
        if proc.poll() is None:  # deadline reached
            _stop(proc)
            break
        # the bot exited by itself before the deadline
        restarts += 1
        if restarts > MAX_RESTARTS:
            print(f"bot.py exited {restarts} times (last code {proc.returncode}); giving up.")
            _output(**{"continue": "false"})
            return 1
        print(f"bot.py exited with code {proc.returncode}; restarting in 15 s ({restarts}/{MAX_RESTARTS})")
        time.sleep(15)

    _output(**{"continue": "true" if more_after else "false"})
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "check":
        sys.exit(check())
    if cmd == "run":
        sys.exit(run())
    sys.exit("usage: gha_session.py check|run")
