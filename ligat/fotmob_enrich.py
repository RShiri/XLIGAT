"""Add FotMob's line-up to a match saved from Sofascore: exact positions (DL, DMC, AMR ...), formation, FotMob player
ids (photos) and each player's big chances missed. One public match page per match (fotmob_pages, no API token).

    py ligat/fotmob_enrich.py --season 2026-27            # every saved match not enriched yet
    py ligat/fotmob_enrich.py --season 2026-27 --force    # all of them again
import_sofascore.py calls enrich() for each match it saves.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
for p in (str(_REPO), str(_REPO / "ligat")):
    if p not in sys.path:
        sys.path.insert(0, p)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import fotmob_pages  # noqa: E402

MATCH_DIR = _REPO / "ligat" / "matches"
PAUSE = 3.0


def _fold(s):
    s = unicodedata.normalize("NFKD", (s or "").replace("ø", "o")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def ws_position(pos_id, lay):
    """FotMob positionId (tens: 1 GK, 3 D, 5 wing-back, 6 DM, 7 M, 8 AM, 10 FW) + layout y (0 = left) -> WhoScored code."""
    if pos_id is None:
        return None
    band = int(pos_id) // 10
    y = (lay or {}).get("y", 0.5)
    side = "L" if y < 0.34 else "R" if y > 0.66 else "C"
    if band <= 1:
        return "GK"
    if band in (2, 3):
        return {"L": "DL", "R": "DR", "C": "DC"}[side]
    if band in (4, 5):
        return {"L": "DML", "R": "DMR", "C": "DMC"}[side]
    if band == 6:
        return "DMC"
    if band == 7:
        return {"L": "ML", "R": "MR", "C": "MC"}[side]
    if band in (8, 9):
        return {"L": "AML", "R": "AMR", "C": "AMC"}[side]
    return "FWL" if y < 0.2 else "FWR" if y > 0.8 else "FW"


def _q(name, value=None):
    d = {"type": {"value": 214 if name == "BigChance" else 0, "displayName": name}}
    if value is not None:
        d["value"] = str(value)
    return d


def enrich(path: Path, verbose=True) -> bool:
    raw = json.loads(path.read_text(encoding="utf-8"))
    fid = path.stem
    pp = fotmob_pages.page_props(f"https://www.fotmob.com/match/{fid}")
    content = (pp or {}).get("content") or {}
    lineup = content.get("lineup") or {}
    if not lineup:
        if verbose:
            print(f"  {fid}: no FotMob line-up")
        return False
    fm_ids, bc_missed, n_pos = [], {}, 0
    pstats = content.get("playerStats") or {}
    for side, key in (("home", "homeTeam"), ("away", "awayTeam")):
        team = lineup.get(key) or {}
        fm = [(p, True) for p in team.get("starters") or []] + [(p, False) for p in team.get("subs") or []]
        by_shirt = {int(p.get("shirtNumber") or -1): p for p, _ in fm}
        by_name = {_fold(p.get("name")): p for p, _ in fm}
        starters = {id(p) for p, s in fm if s}
        if team.get("formation"):
            raw[side]["formation_name"] = team["formation"]
        for pl in raw[side].get("players") or []:
            p = by_shirt.get(int(pl.get("shirtNo") or -2))
            if p is None or (_fold(p.get("name"))[:4] not in _fold(pl["name"]) and _fold(pl["name"])[-4:] not in _fold(p.get("name"))):
                p = by_name.get(_fold(pl["name"])) or p
            if p is None:
                continue
            fm_ids.append({"team": side, "player": pl["name"], "fotmob_id": p.get("id")})
            code = ws_position(p.get("positionId"), p.get("horizontalLayout"))
            if code and id(p) in starters and pl.get("isFirstEleven"):
                pl["position"] = code
                n_pos += 1
            elif code:
                pl["_fotmob_position"] = code
            for g in (pstats.get(str(p.get("id"))) or {}).get("stats") or []:
                for _, s in (g.get("stats") or {}).items():
                    if s.get("key") == "big_chance_missed_title":
                        v = (s.get("stat") or {}).get("value")
                        if v:
                            bc_missed[pl["playerId"]] = int(v)
    raw["_fotmob_player_ids"] = fm_ids
    # big chances missed, per player (FotMob), instead of the team share chosen at import
    if bc_missed:
        shots = [e for e in raw.get("events") or [] if e.get("isShot") and e["type"]["displayName"] != "Goal"]
        for e in shots:
            e["qualifiers"] = [x for x in e["qualifiers"] if x["type"]["displayName"] != "BigChance"]
        for pid, n in bc_missed.items():
            mine = sorted([e for e in shots if e.get("playerId") == pid], key=lambda e: -float(e.get("_loc_xg") or 0))
            for e in mine[:n]:
                e["qualifiers"].append(_q("BigChance"))
    raw["_fotmob_enriched"] = True
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    if verbose:
        print(f"  {fid}: {n_pos} positions, {len(fm_ids)} FotMob ids, big chances missed {sum(bc_missed.values())}")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", default="2026-27")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    done = 0
    for p in sorted((MATCH_DIR / a.season).glob("*.json")):
        raw = json.loads(p.read_text(encoding="utf-8"))
        if raw.get("_fotmob_enriched") and not a.force:
            continue
        if done:
            time.sleep(PAUSE)
        enrich(p)
        done += 1
    print(f"{done} match(es) enriched")


if __name__ == "__main__":
    main()
