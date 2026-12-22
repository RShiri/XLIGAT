"""Ligat HaAl's own updater, apart from every other league (the user's choice, 2026-12-22): the site changes once
per round, two days after the round's last match, never after each match.

Run once a day by the scheduled task \\RSoccer\\RSoccer_Ligat (RSoccer/tools/register_ligat_task.ps1):

  1. refresh the FotMob schedule (results, postponements: no browser);
  2. a round is DUE when all its matches are over (a match still unplayed 3+ days after its date is left
     out: postponed) and its last match kicked off 48 h+ ago, and the round is not published yet;
  3. for each due round: the Sofascore file the user saves by hand (ligat/sofascore_saver.js ->
     Downloads\\ligat_26-27_r<N>.json) is imported (FotMob positions added), the dashboard rebuilt and
     RSoccer published (sync_all.publish, which takes the publish lock). No file yet = a Windows
     notification asking for it, and the round waits for the next day's run.

Nothing here contacts WhoScored. State: ligat/matches/round_state.json (published rounds), log: ligat/round_update.log.
    py ligat/round_update.py            # what the task runs
    py ligat/round_update.py --check    # show the rounds and what would happen, change nothing
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RSOCCER = REPO.parent / "RSoccer"
STATE = REPO / "ligat" / "matches" / "round_state.json"
LOG = REPO / "ligat" / "round_update.log"
DL = Path(os.environ.get("LIGAT_SOFASCORE_DIR") or Path.home() / "Downloads")
PY = sys.executable.replace("pythonw.exe", "python.exe")
WAIT = dt.timedelta(hours=48)
POSTPONED = dt.timedelta(days=3)
if hasattr(sys.stdout, "reconfigure") and sys.stdout:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def log(msg):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M} {msg}"
    try:
        print(line)
    except Exception:
        pass
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run(argv, cwd=REPO):
    env = dict(os.environ, PYTHONUTF8="1", LIGAT_SKIP_DASHBOARD_REFRESH="1")
    p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        log(f"  rc={p.returncode}: {' '.join(map(str, argv[1:3]))}: {(p.stderr or p.stdout)[-300:]!r}")
    return p.returncode, p.stdout


def season():
    return sorted(p.stem.split("_", 1)[1] for p in (REPO / "ligat" / "schedules").glob("SCHEDULE_*.json"))[-1]


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def kickoff(m):
    try:
        return dt.datetime.fromisoformat(m["kickoff_utc"])
    except (KeyError, TypeError, ValueError):
        return dt.datetime.fromisoformat(m["date"] + "T18:00:00+00:00")


def rounds(s, now):
    """{round: (status, last kickoff)}; status "due", "waiting" (not 48 h yet) or "open" (matches to play)."""
    by = {}
    for m in load(REPO / "ligat" / "schedules" / f"SCHEDULE_{s}.json", {}).get("matches", []):
        if m.get("matchday") is not None:
            by.setdefault(int(m["matchday"]), []).append(m)
    out = {}
    for r, ms in sorted(by.items()):
        played = [m for m in ms if m.get("finished")]
        left = [m for m in ms if not m.get("finished") and now - kickoff(m) < POSTPONED]
        if left or not played:
            out[r] = ("open", None)
            continue
        last = max(kickoff(m) for m in played)
        out[r] = ("due" if now - last >= WAIT else "waiting", last)
    return out


def notify(title, text):
    """A Windows toast (no module needed); a failure is only logged."""
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null;"
          "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
          f"$t = $x.GetElementsByTagName('text'); $t.Item(0).InnerText = '{title}'; $t.Item(1).InnerText = '{text}';"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('RSoccer').Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
    except Exception as e:
        log(f"  notification failed: {e!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="show the rounds, change nothing")
    ap.add_argument("--no-push", action="store_true", help="build, but do not publish RSoccer")
    a = ap.parse_args()
    s = season()
    if not a.check:
        run([PY, "ligat/build_schedule.py", "--season", s])
    now = dt.datetime.now(dt.timezone.utc)
    st = load(STATE, {})
    done = set(st.get(s, []))
    R = rounds(s, now)
    due = [r for r, (k, _) in R.items() if k == "due" and r not in done]
    if a.check:
        for r, (k, last) in R.items():
            f = DL / f"ligat_{s[2:]}_r{r}.json"
            print(f"round {r:2}: {'published' if r in done else k:9} last kick-off {last:%d.%m %H:%M}" if last else
                  f"round {r:2}: {'published' if r in done else k}", "| file in Downloads" if f.exists() else "")
        return
    if not due:
        log(f"ligat: nothing due ({len(done)} rounds published)")
        return
    ready, missing = [], []
    for r in due:
        (ready if (DL / f"ligat_{s[2:]}_r{r}.json").exists() else missing).append(r)
    if missing:
        log(f"ligat: rounds {missing} are due, waiting for their Sofascore file in Downloads")
        notify("ליגת העל: מחזור " + ", ".join(map(str, missing)) + " מוכן",
               "פתח את Sofascore, הדבק את sofascore_saver.js והקלד " + ",".join(map(str, missing)))
    if not ready:
        return
    rc, out = run([PY, "ligat/import_sofascore.py", "--season", s, "--dir", str(DL)])
    log(f"ligat: rounds {ready}: import rc={rc}: {out.strip().splitlines()[-1] if out.strip() else ''}")
    if rc:
        return
    rc, _ = run([PY, "ligat_dashboard/build_site.py"])
    if rc:
        log("ligat: build failed, will retry tomorrow")
        return
    if not a.no_push:
        sys.path.insert(0, str(RSOCCER / "tools"))
        import sync_all as S            # the one publish (lock, generated paths only)
        if not S.publish(True, [f"Ligat HaAl round {', '.join(map(str, ready))}"]):
            log("ligat: RSoccer publish refused or failed, will retry tomorrow")
            return
    st[s] = sorted(done | set(ready))
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    log(f"ligat: rounds {ready} published")


if __name__ == "__main__":
    main()
