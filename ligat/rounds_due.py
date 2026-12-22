"""Ligat HaAl rounds waiting for their Sofascore file. Read-only: changes nothing, makes no request.

A round is due when its last match was 2+ days ago (a match unplayed 3+ days after its date counts as
postponed) and not every finished match of it has been imported from Sofascore. One short Hebrew line per
round: number, dates, the file to save, and whether the official highlights were found. Nothing due: `none`.

    py -3.12 ligat/rounds_due.py
A Claude scheduled task runs it daily and tells the user which round to save (ligat/sofascore_saver.js).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "ligat"))
from round_update import rounds, season, load, kickoff  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def videos():
    p = REPO.parent / "RSoccer" / "pv" / "video" / "ligat.js"
    try:
        t = p.read_text(encoding="utf-8")
        return json.loads(re.search(r"=\s*(\{.*\})\s*;?\s*$", t, re.S).group(1))
    except (OSError, AttributeError, ValueError):
        return {}


def imported(s, fid):
    raw = load(REPO / "ligat" / "matches" / s / f"{fid}.json", None)
    return bool(raw) and "sofascore" in (raw.get("_sources") or [])


def main():
    s = season()
    now = dt.datetime.now(dt.timezone.utc)
    sched = load(REPO / "ligat" / "schedules" / f"SCHEDULE_{s}.json", {}).get("matches", [])
    vid = videos()
    out = []
    for r, (k, last) in rounds(s, now).items():
        if k != "due":
            continue
        ms = [m for m in sched if m.get("matchday") == r and m.get("finished")]
        if all(imported(s, m["fotmob_id"]) for m in ms):
            continue
        days = sorted({kickoff(m).astimezone().date() for m in ms})
        when = f"{days[0]:%d.%m}" + (f"–{days[-1]:%d.%m}" if days[-1] != days[0] else "")
        nv = sum(1 for m in ms if str(m["fotmob_id"]) in vid)
        out.append(f"מחזור {r} ({when}): לשמור ligat_{s[2:]}_r{r}.json מ-Sofascore, להקליד {r} · "
                   f"תקצירים: {nv}/{len(ms)} נמצאו")
    print("\n".join(out) if out else "none")


if __name__ == "__main__":
    main()
