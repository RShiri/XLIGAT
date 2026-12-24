"""Import Ligat HaAl matches saved from Sofascore (ligat/sofascore_saver.js, run in your own browser).

    py ligat/import_sofascore.py --season 2026-27 --dir "%USERPROFILE%\\Downloads"            # every ligat_*.json there
    py ligat/import_sofascore.py --season 2026-27 --dir ... --dry-run                         # only report
    py ligat/import_sofascore.py --season 2026-27 --list                                      # finished matches still missing

Nothing is fetched from Sofascore here. Each saved match is turned into a WhoScored-shaped matchCentreData
(events with x/y, qualifiers, players, substitutions, cards) and saved with scrape_whoscored.save_match, so the
builders read it like any other match. What Sofascore does not have:
  * a time for each pass / defensive action / dribble: they keep the player's own order and are spread evenly over
    the minutes he was on the pitch. Only shots, goals, cards and substitutions have real times. The raw file says
    so ("_no_event_times": true): anything that follows a move in order (chains, VAEP, live pitch) must skip it.
  * the receiver of a pass, and BigChance per shot: the match's big-chance counts (scored / missed) go to the shots
    with the highest location-only xG among goals / other shots.
Coordinates: actions use WhoScored's frame already (x 0 -> 100 toward the opponent's goal, y 100 = left).
The shot map measures x from the goal line; its y orientation is decided per file by lining shots up with the
key passes that ended where they were taken (printed).
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from ligat.scrape_whoscored import load_schedule, save_match, MATCH_DIR  # noqa: E402
from ligat import fotmob_enrich  # noqa: E402
import time

T = {"Pass": 1, "TakeOn": 3, "Tackle": 7, "Interception": 8, "Save": 10, "Clearance": 12, "MissedShots": 13,
     "ShotOnPost": 14, "SavedShot": 15, "Goal": 16, "Card": 17, "SubstitutionOff": 18, "SubstitutionOn": 19,
     "BallRecovery": 49, "Start": 32, "End": 30}
Q = {"Longball": 1, "Cross": 2, "Head": 15, "RightFoot": 20, "OtherBodyPart": 21, "RegularPlay": 22, "FastBreak": 23,
     "SetPiece": 24, "FromCorner": 25, "DirectFreekick": 26, "OwnGoal": 28, "Assisted": 29, "Penalty": 9,
     "LeftFoot": 72, "Blocked": 82, "OutfielderBlock": 94, "GoalMouthY": 102, "GoalMouthZ": 103, "PassEndX": 140,
     "PassEndY": 141, "BigChance": 214, "KeyPass": 11113, "IntentionalGoalAssist": 154, "Yellow": 31, "Red": 33,
     "SecondYellow": 32, "CornerTaken": 6, "GoalKick": 124, "Throughball": 4, "SmallBoxCentre": 16, "BoxCentre": 17, "OutOfBoxCentre": 18, "SmallBoxLeft": 60,
     "SmallBoxRight": 61, "BoxLeft": 63, "BoxRight": 64, "OutOfBoxLeft": 65, "OutOfBoxRight": 66}
OK = {"value": 1, "displayName": "Successful"}
NOK = {"value": 0, "displayName": "Unsuccessful"}
POS = {"G": "GK", "D": "DC", "M": "MC", "F": "FW"}


def q(name, value=None):
    d = {"type": {"value": Q.get(name, 0), "displayName": name}}
    if value is not None:
        d["value"] = str(value)
    return d


def _key(name):
    s = (name or "").lower().replace("petach", "petah").replace("be'er", "beer")
    s = re.sub(r"\b(fc|f\.c\.|sc|ironi|hapoel|maccabi|bnei)\b", lambda m: m.group(0)[:3], s)
    return re.sub(r"[^a-z0-9]", "", s)


def find_fixture(fixtures, home, away, kick):
    """Same date (±1 day), then the closest pair of club names."""
    best, score = None, 0.0
    for f in fixtures:
        fd = (f.get("kickoff_utc") or f.get("date") or "")[:10]
        try:
            if abs((date.fromisoformat(fd) - kick).days) > 1:
                continue
        except ValueError:
            continue
        s = (difflib.SequenceMatcher(None, _key(home), _key(f["home"])).ratio()
             + difflib.SequenceMatcher(None, _key(away), _key(f["away"])).ratio())
        if s > score:
            best, score = f, s
    return best if score >= 1.3 else None


def _zone(x, y):
    side = "Left" if y > 63.2 else "Right" if y < 36.8 else "Centre"
    if x >= 94.2 and 36.8 <= y <= 63.2:
        return "SmallBox" + side
    if x >= 83.0 and 21.1 <= y <= 78.9:
        return "Box" + ("Left" if y > 63.2 else "Right" if y < 36.8 else "Centre")
    return "OutOfBox" + side


def _loc_xg(x, y, head, pen):
    """Location-only xG, used only to choose which shots carry the match's big-chance count."""
    if pen:
        return 0.76
    dx, dy = (100 - x) * 1.05, (y - 50) * 0.68
    d = math.hypot(dx, dy)
    a = math.atan2(7.32 * dx, dx * dx + dy * dy - (7.32 / 2) ** 2)
    a = a if a > 0 else a + math.pi
    z = -1.1 + 1.6 * a - 0.09 * d - (0.9 if head else 0.0)
    return 1 / (1 + math.exp(-z))


def _period(minute):
    return {"value": 1, "displayName": "FirstHalf"} if minute < 45 else {"value": 2, "displayName": "SecondHalf"}



def name_assisters(events, incidents):
    """Give every goal the assister Sofascore names in its incidents (assist1), as _assist_player_id, and his pass
    (isAssist) as _assist_event_id. None = no assist. relatedPlayerId stays the nearest key pass: a guess from the
    pass ends, right for only about half of the goals, that the xG model reads as the pass before the shot.
    Returns how many goals changed."""
    def has(e, name):
        return any(x["type"]["displayName"] == name for x in e.get("qualifiers") or [])
    left = [i for i in incidents if i.get("incidentType") == "goal" and i.get("incidentClass") != "ownGoal"]
    passes = [e for e in events if e["type"]["displayName"] == "Pass" and has(e, "IntentionalGoalAssist")]
    changed = 0
    for g in events:
        if g["type"]["displayName"] != "Goal" or g.get("isOwnGoal"):
            continue
        same = [i for i in left if (i.get("player") or {}).get("id") == g.get("playerId")
                and abs(int(i.get("time") or 0) - g["minute"]) <= 1]
        inc = min(same, key=lambda i: abs(int(i.get("time") or 0) - g["minute"]), default=None)
        if inc:
            left.remove(inc)
        pid = ((inc or {}).get("assist1") or {}).get("id")
        mine = [e for e in passes if pid is not None and e.get("playerId") == pid]
        ps = min(mine, key=lambda e: math.hypot(e.get("endX", e["x"]) - g["x"], e.get("endY", e["y"]) - g["y"]), default=None)
        if ps:
            passes.remove(ps)
        new = {"_assist_player_id": pid, "_assist_event_id": ps["eventId"] if ps else None}
        if any(k not in g or g[k] != v for k, v in new.items()):
            g.update(new)
            changed += 1
    return changed


def add_assisters(path, m):
    """name_assisters() for a match saved before 2026-12-24. True when the file changed."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if "sofascore" not in (raw.get("_sources") or []) or \
            not name_assisters(raw.get("events") or [], (m.get("incidents") or {}).get("incidents") or []):
        return False
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return True


def convert(m, shot_flip_y=None):
    """One saved Sofascore match -> (matchCentreData, extras, notes)."""
    ev = m["event"]
    lu = m.get("lineups") or {}
    tid = {"home": ev["homeTeam"]["id"], "away": ev["awayTeam"]["id"]}
    team_of, names, players = {}, {}, {"home": [], "away": []}
    for side in ("home", "away"):
        for p in (lu.get(side) or {}).get("players") or []:
            pid, pl = p["player"]["id"], p["player"]
            team_of[pid] = side
            names[str(pid)] = pl.get("name") or pl.get("shortName") or str(pid)
            st = p.get("statistics") or {}
            pos = "Sub" if p.get("substitute") else POS.get(p.get("position") or pl.get("position") or "", "MC")
            entry = {"playerId": pid, "shirtNo": int(p.get("shirtNumber") or p.get("jerseyNumber") or 0),
                     "name": names[str(pid)], "position": pos, "isFirstEleven": not p.get("substitute"),
                     "isManOfTheMatch": False, "field": side, "stats": {}}
            if st.get("rating"):
                entry["stats"]["ratings"] = {"90": float(st["rating"])}
            # per-player counts that have no location in Sofascore (WhoScored keeps them as {minute: n})
            for ws_k, sf_k in (("passesTotal", "totalPass"), ("passesAccurate", "accuratePass"), ("touches", "touches"),
                               ("tacklesTotal", "totalTackle"), ("interceptions", "interceptionWon"),
                               ("aerialsWon", "aerialWon"), ("aerialsLost", "aerialLost"), ("dribblesWon", "wonContest"),
                               ("dribblesAttempted", "totalContest"), ("foulsCommited", "fouls"), ("wasFouled", "wasFouled"),
                               ("clearances", "totalClearance"), ("dispossessed", "dispossessed"), ("totalSaves", "saves"),
                               ("possessionLost", "possessionLostCtrl"), ("duelsWon", "duelWon"), ("duelsLost", "duelLost")):
                if st.get(sf_k):
                    entry["stats"][ws_k] = {"90": float(st[sf_k])}
            players[side].append(entry)

    incidents = sorted((m.get("incidents") or {}).get("incidents") or [],
                       key=lambda i: (i.get("time") or 0, i.get("addedTime") or 0, i.get("reversedPeriodTime") or 0))
    end_min = 90
    # the last minute anything happened (Sofascore's period markers say addedTime 999 = unknown)
    for i in list(incidents) + list((m.get("shotmap") or {}).get("shotmap") or []):
        add_t = int(i.get("addedTime") or 0)
        if 0 <= add_t < 30 and int(i.get("time") or 0) >= 90:
            end_min = max(end_min, 90 + add_t)
    end_min = min(end_min, 100)
    on = {pid: (0 if any(pl["playerId"] == pid and pl["isFirstEleven"] for s in players.values() for pl in s) else None)
          for pid in team_of}
    off = {pid: end_min for pid in team_of}
    events, nid = [], [0]

    def add(side, typ, minute, second=0, pid=None, x=0.0, y=0.0, outcome=True, quals=(), **kw):
        nid[0] += 1
        e = {"id": float(nid[0]), "eventId": nid[0], "minute": int(minute), "second": int(second), "teamId": tid[side],
             "x": round(float(x), 1), "y": round(float(y), 1), "expandedMinute": int(minute), "period": _period(minute),
             "type": {"value": T[typ], "displayName": typ}, "outcomeType": OK if outcome else NOK,
             "qualifiers": list(quals), "isTouch": typ not in ("Card", "SubstitutionOn", "SubstitutionOff", "Start", "End")}
        if pid is not None:
            e["playerId"] = pid
        e.update(kw)
        events.append(e)
        return e

    for side in ("home", "away"):
        add(side, "Start", 0)
    # substitutions and cards (real times)
    for i in incidents:
        t = i.get("incidentType")
        mnt = int(i.get("time") or 0)
        if t == "substitution":
            pin, pout = (i.get("playerIn") or {}).get("id"), (i.get("playerOut") or {}).get("id")
            side = team_of.get(pin) or team_of.get(pout) or ("home" if i.get("isHome") else "away")
            if pout:
                off[pout] = mnt
                a = add(side, "SubstitutionOff", mnt, pid=pout, relatedPlayerId=pin)
            if pin:
                on[pin] = mnt
                b = add(side, "SubstitutionOn", mnt, pid=pin, relatedPlayerId=pout)
                if pout:
                    a["relatedEventId"], b["relatedEventId"] = b["eventId"], a["eventId"]
        elif t == "card" and (i.get("player") or {}).get("id"):
            pid = i["player"]["id"]
            cls = {"yellow": "Yellow", "red": "Red", "yellowRed": "SecondYellow"}.get(i.get("incidentClass"), "Yellow")
            if cls in ("Red", "SecondYellow"):
                off[pid] = min(off.get(pid, end_min), mnt)
            add(team_of.get(pid, "home" if i.get("isHome") else "away"), "Card", mnt, pid=pid, quals=[q(cls)],
                cardType={"value": Q[cls], "displayName": cls})

    # every player's actions, in his own order, spread over his minutes on the pitch
    acts = m.get("actions") or {}
    keypasses = []
    for pid_s, rb in acts.items():
        pid = int(pid_s)
        side = team_of.get(pid)
        if not side or not isinstance(rb, dict) or "error" in rb:
            continue
        seq = []
        for k in ("passes", "dribbles", "defensive"):       # ball carries are kept apart (no WhoScored event)
            seq += [(k, a) for a in rb.get(k) or []]
        t0, t1 = on.get(pid) or 0, off.get(pid, end_min)
        if on.get(pid) is None and not seq:
            continue
        n = len(seq)
        for j, (k, a) in enumerate(seq):
            tt = t0 + (t1 - t0) * (j + 0.5) / max(n, 1)
            mnt, sec = int(tt), int((tt % 1) * 60)
            pc = a.get("playerCoordinates") or {}
            x, y = pc.get("x", 0), pc.get("y", 0)
            typ = a.get("eventActionType")
            good = bool(a.get("outcome"))
            if k == "passes":
                ec = a.get("passEndCoordinates") or {}
                has_end = ec.get("x") is not None and ec.get("y") is not None
                qs = [q("PassEndX", ec.get("x")), q("PassEndY", ec.get("y"))] if has_end else []
                if typ == "cross":
                    qs.append(q("Cross"))
                if a.get("isLongBall"):
                    qs.append(q("Longball"))
                if a.get("keypass"):
                    qs.append(q("KeyPass"))
                if a.get("isAssist"):
                    qs.append(q("IntentionalGoalAssist"))
                e = add(side, "Pass", mnt, sec, pid, x, y, good, qs, _untimed=True,
                        **({"endX": ec["x"], "endY": ec["y"]} if has_end else {}))
                if a.get("keypass") or a.get("isAssist"):
                    keypasses.append(e)
            elif k == "dribbles":
                add(side, "TakeOn", mnt, sec, pid, x, y, good)
            else:
                mapping = {"tackle": "Tackle", "interception": "Interception", "ball-recovery": "BallRecovery",
                           "clearance": "Clearance", "block": "Save"}
                if typ not in mapping:
                    continue
                qs = [q("OutfielderBlock")] if typ == "block" else []
                add(side, mapping[typ], mnt, sec, pid, x, y, good if typ in ("tackle",) else True, qs)

    # shots (real times); y orientation of the shot map decided against the key passes
    shots = (m.get("shotmap") or {}).get("shotmap") or []

    def shot_xy(s, flip):
        pc = s.get("playerCoordinates") or {}
        return 100 - float(pc.get("x", 0)), (100 - float(pc.get("y", 50))) if flip else float(pc.get("y", 50))
    if shot_flip_y is None:
        cost = {}
        for flip in (False, True):
            tot = 0.0
            for s in shots:
                sx, sy = shot_xy(s, flip)
                side = "home" if s.get("isHome") else "away"
                ds = [math.hypot(e.get("endX", e["x"]) - sx, e.get("endY", e["y"]) - sy) for e in keypasses
                      if e["teamId"] == tid[side]]
                if ds:
                    tot += min(min(ds), 30)
            cost[flip] = tot
        shot_flip_y = cost[True] < cost[False]
    stats = _team_stats(m)
    rows = []
    for s in shots:
        side = "home" if s.get("isHome") else "away"
        pid = (s.get("player") or {}).get("id")
        if pid in team_of:
            side_p = team_of[pid]
        else:
            side_p = side
        sx, sy = shot_xy(s, shot_flip_y)
        st = s.get("shotType")
        own = s.get("goalType") == "own"
        sit = s.get("situation") or "regular"
        pen = sit == "penalty" or s.get("goalType") == "penalty"
        body = {"right-foot": "RightFoot", "left-foot": "LeftFoot", "head": "Head"}.get(s.get("bodyPart"), "OtherBodyPart")
        qs = [q(body), q(_zone(sx, sy))]
        qs.append(q({"corner": "FromCorner", "set-piece": "SetPiece", "throw-in-set-piece": "SetPiece",
                     "free-kick": "DirectFreekick", "penalty": "Penalty", "fast-break": "FastBreak"}.get(sit, "RegularPlay")))
        if pen and not any(x["type"]["displayName"] == "Penalty" for x in qs):
            qs.append(q("Penalty"))
        if s.get("goalMouthCoordinates"):
            gm = s["goalMouthCoordinates"]
            qs += [q("GoalMouthY", gm.get("y")), q("GoalMouthZ", gm.get("z"))]
        typ = {"goal": "Goal", "save": "SavedShot", "miss": "MissedShots", "post": "ShotOnPost", "block": "SavedShot"}.get(st, "MissedShots")
        if st == "block":
            qs.append(q("Blocked"))
        if own:
            qs.append(q("OwnGoal"))
        tt = int(s.get("time") or 0)
        sec = int(s.get("timeSeconds") or tt * 60) % 60
        e = add(side_p, typ, tt, sec, pid, sx, sy, True, qs, isShot=not own, isGoal=(typ == "Goal"),
                **({"isOwnGoal": True} if own else {}))
        e["_loc_xg"] = round(_loc_xg(sx, sy, body == "Head", pen), 4)
        rows.append((e, side_p, typ == "Goal", e["_loc_xg"]))
        # the pass that made it: a team-mate's key pass that ended where the shot was taken. Passes have no
        # times (_untimed), so the xG models link only through relatedEventId, never "the pass just before".
        if not pen and not own:
            near = sorted((math.hypot(k.get("endX", k["x"]) - sx, k.get("endY", k["y"]) - sy), k["eventId"], k)
                          for k in keypasses if k["teamId"] == tid[side_p] and k.get("playerId") != pid
                          and not k.get("_used"))
            if near and near[0][0] <= 12:
                kp = near[0][2]
                kp["_used"] = True
                e["relatedEventId"], e["relatedPlayerId"] = kp["eventId"], kp.get("playerId")
                e["qualifiers"].append(q("Assisted"))
                if "endX" not in kp:            # a touch-on with no end in Sofascore: it went to this shot
                    kp["endX"], kp["endY"] = sx, sy
                    kp["qualifiers"] += [q("PassEndX", sx), q("PassEndY", sy)]
        # the keeper's save
        gk = (s.get("goalkeeper") or {}).get("id")
        if st == "save" and gk in team_of:
            add(team_of[gk], "Save", tt, sec, gk, 100 - sx, 100 - sy, True, [])
    # big chances: the match's counts go to the shots with the highest location xG
    for side in ("home", "away"):
        scored = stats.get("bigChanceScored", {}).get(side)
        missed = stats.get("bigChanceMissed", {}).get(side)
        if scored is None and missed is None:
            continue
        mine = [r for r in rows if r[1] == side and not r[0].get("isOwnGoal")]
        for want, goals in ((scored or 0, True), (missed or 0, False)):
            for r in sorted([r for r in mine if r[2] == goals], key=lambda r: -r[3])[:int(want)]:
                r[0]["qualifiers"].append(q("BigChance"))
    # set pieces and through balls, which Sofascore does not tag per pass, from where the pass starts; the
    # counts are capped by Sofascore's own match totals (corner kicks, goal kicks, accurate through balls)
    gks = {p["playerId"] for s_ in players.values() for p in s_ if p["position"] == "GK"} | \
          {p["player"]["id"] for s_ in ("home", "away") for p in (lu.get(s_) or {}).get("players") or [] if p.get("position") == "G"}
    for side in ("home", "away"):
        mine = [e for e in events if e["type"]["displayName"] == "Pass" and e["teamId"] == tid[side]]
        for e in mine:
            if e["x"] >= 98.5 and (e["y"] <= 1.5 or e["y"] >= 98.5):
                e["qualifiers"].append(q("CornerTaken"))
        want = int((stats.get("goalKicks") or {}).get(side) or 0)
        cand = [e for e in mine if e.get("playerId") in gks and e["x"] <= 12 and 30 <= e["y"] <= 70]
        for e in sorted(cand, key=lambda e: min(math.hypot(e["x"] - 5.5, e["y"] - yy) for yy in (40, 50, 60)))[:want]:
            e["qualifiers"].append(q("GoalKick"))
        want = int((stats.get("accurateThroughBall") or {}).get(side) or 0)
        def tb(e):        # a forward ball into the last third, through the middle channels
            dx = e.get("endX", e["x"]) - e["x"]
            return dx if dx >= 12 and e.get("endX", 0) >= 70 and 15 <= e.get("endY", 50) <= 85 else -1
        cand = [e for e in mine if e["outcomeType"]["value"] == 1 and tb(e) > 0
                and not any(x["type"]["displayName"] in ("Cross", "CornerTaken") for x in e["qualifiers"])]
        for e in sorted(cand, key=lambda e: -tb(e))[:want]:
            e["qualifiers"].append(q("Throughball"))
    # per-player shot and key-pass counts, like WhoScored's per-player stats
    for side in ("home", "away"):
        for pl in players[side]:
            mine = [e for e in events if e.get("playerId") == pl["playerId"]]
            n_sh = sum(1 for e in mine if e.get("isShot"))
            n_ot = sum(1 for e in mine if e.get("isShot") and (e["type"]["displayName"] == "Goal" or (
                e["type"]["displayName"] == "SavedShot" and not any(x["type"]["displayName"] == "Blocked" for x in e["qualifiers"]))))
            n_kp = sum(1 for e in mine if e["type"]["displayName"] == "Pass" and any(x["type"]["displayName"] == "KeyPass" for x in e["qualifiers"]))
            for k, v in (("shotsTotal", n_sh), ("shotsOnTarget", n_ot), ("passesKey", n_kp)):
                if v:
                    pl["stats"][k] = {"90": float(v)}
    name_assisters(events, incidents)
    for side in ("home", "away"):
        add(side, "End", end_min)
    events.sort(key=lambda e: (e["minute"], e["second"], e["eventId"]))
    for e in events:
        e.pop("_used", None)
        if e["type"]["displayName"] == "Pass" and "endX" not in e:
            # still no end (no shot matched): a touch that stayed where it was played
            e["endX"], e["endY"] = e["x"], e["y"]
            e["qualifiers"] += [q("PassEndX", e["x"]), q("PassEndY", e["y"])]
    hs, as_ = (ev.get("homeScore") or {}).get("current"), (ev.get("awayScore") or {}).get("current")
    hh, ah = (ev.get("homeScore") or {}).get("period1"), (ev.get("awayScore") or {}).get("period1")
    mcd = {"home": {"teamId": tid["home"], "name": ev["homeTeam"]["name"], "players": players["home"],
                    "scores": {"fulltime": hs, "halftime": hh}, "field": "home",
                    "formation_name": (lu.get("home") or {}).get("formation")},
           "away": {"teamId": tid["away"], "name": ev["awayTeam"]["name"], "players": players["away"],
                    "scores": {"fulltime": as_, "halftime": ah}, "field": "away",
                    "formation_name": (lu.get("away") or {}).get("formation")},
           "events": events, "playerIdNameDictionary": names,
           "startTime": datetime.fromtimestamp(ev["startTimestamp"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")}
    carries = [{"team": team_of.get(int(p)), "playerId": int(p), "x": (c.get("playerCoordinates") or {}).get("x"),
                "y": (c.get("playerCoordinates") or {}).get("y"), "endX": (c.get("passEndCoordinates") or {}).get("x"),
                "endY": (c.get("passEndCoordinates") or {}).get("y")}
               for p, rb in acts.items() if isinstance(rb, dict) for c in rb.get("ball-carries") or []]
    extras = {"_no_event_times": True, "_sofascore_id": ev["id"], "_sofascore_stats": stats,
              "_sofascore_momentum": [(g.get("minute"), g.get("value")) for g in (m.get("graph") or {}).get("graphPoints") or []],
              "_sofascore_avgpos": {side: [{"playerId": (a.get("player") or {}).get("id"), "x": a.get("averageX"),
                                            "y": a.get("averageY"), "n": a.get("pointsCount")}
                                           for a in (m.get("average-positions") or {}).get(side) or []]
                                    for side in ("home", "away")},
              "_sofascore_carries": carries,
              "_sofascore_formations": {s: (lu.get(s) or {}).get("formation") for s in ("home", "away")}}
    notes = {"shot_flip_y": shot_flip_y, "shots": len(shots), "passes": sum(1 for e in events if e["type"]["displayName"] == "Pass"),
             "players_without_actions": sum(1 for p, rb in acts.items() if not isinstance(rb, dict) or "error" in rb)}
    return mcd, extras, notes


def _team_stats(m):
    out = {}
    for per in (m.get("statistics") or {}).get("statistics") or []:
        if per.get("period") != "ALL":
            continue
        for g in per.get("groups") or []:
            for it in g.get("statisticsItems") or []:
                k = it.get("key") or it.get("name")
                out[k] = {"home": it.get("homeValue"), "away": it.get("awayValue")}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", default="2026-27")
    ap.add_argument("--dir")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="replace a match already saved")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--no-fotmob", action="store_true", help="skip FotMob's line-up (positions, photos, big chances)")
    a = ap.parse_args()
    fixtures = load_schedule(a.season)
    if a.list:
        miss = [f for f in fixtures if f.get("finished") and not (MATCH_DIR / a.season / f"{f['fotmob_id']}.json").exists()]
        for f in miss:
            print(f"  round {f.get('matchday')}: {f['home']} v {f['away']} ({f.get('date')})")
        print(f"{len(miss)} finished match(es) not saved yet")
        return
    if not a.dir:
        raise SystemExit("--dir is needed")
    files = sorted(Path(a.dir).glob("ligat_*.json"))
    done = skipped = failed = named = 0
    for fp in files:
        data = json.loads(fp.read_text(encoding="utf-8"))
        for m in data.get("matches") or []:
            ev = m["event"]
            kick = datetime.fromtimestamp(ev["startTimestamp"], timezone.utc).date()
            f = find_fixture(fixtures, ev["homeTeam"]["name"], ev["awayTeam"]["name"], kick)
            label = f"{ev['homeTeam']['name']} v {ev['awayTeam']['name']} {kick}"
            if not f:
                print(f"  ? no fixture for {label}")
                failed += 1
                continue
            out = MATCH_DIR / a.season / f"{f['fotmob_id']}.json"
            if out.exists() and not a.force:
                skipped += 1
                if not a.dry_run and add_assisters(out, m):
                    named += 1
                continue
            try:
                mcd, extras, notes = convert(m)
            except Exception as exc:  # one bad match must not stop the rest
                print(f"  ! {label}: {exc!r}")
                failed += 1
                continue
            print(f"  {label} -> {f['fotmob_id']}  shots {notes['shots']}, passes {notes['passes']}, "
                  f"shot y {'flipped' if notes['shot_flip_y'] else 'as is'}"
                  + (f", {notes['players_without_actions']} player(s) without actions" if notes['players_without_actions'] else ""))
            if a.dry_run:
                continue
            p = save_match(mcd, f, a.season)
            raw = json.loads(p.read_text(encoding="utf-8"))
            raw.update(extras)
            raw["_sources"] = ["sofascore"]
            raw.setdefault("meta", {})["competition"] = "Ligat HaAl"
            raw["meta"]["country"] = "Israel"
            p.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
            done += 1
            if not a.no_fotmob:
                try:
                    if done > 1:
                        time.sleep(fotmob_enrich.PAUSE)
                    fotmob_enrich.enrich(p)
                except Exception as exc:  # FotMob is extra: the match stays saved without it
                    print(f"    (FotMob line-up not added: {exc!r}; run ligat/fotmob_enrich.py later)")
    print(f"{done} saved, {skipped} already there (--force to replace), {failed} not matched or failed, from {len(files)} file(s)"
          + (f"; assisters added to {named} saved match(es)" if named else ""))


if __name__ == "__main__":
    main()
