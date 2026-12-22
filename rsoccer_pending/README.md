# Drafts for RSoccer (not applied yet)

Apply only once RSoccer is free (another session is publishing it):

* `league.json` -> `RSoccer/leagues/ligat/league.json` (status stays "planned"; `split` and `zones` need the
  front-end work in `site/` before "live"; zones: check the 2027-28 UEFA places).
* `teams_he.ligat.json` -> merge into `RSoccer/leagues/teams_he.json`.
* `tools/new_league.py` preset (add to PRESETS):

      "ligat": dict(name="Ligat HaAl", he="ליגת העל", country="Israel", country_he="ישראל", fotmob=127,
                    ws_url="https://www.whoscored.com/Regions/107/Tournaments/97/Israel-Ligat-ha-Al",
                    accent="#22d3c5", teams=14, order=7, ccode="ISR",
                    fotmob_names=["ligat ha'al", "ligat haal", "ligat ha al"]),

  plus `--fotmob-only`-style handling: WhoScored has no events for Israel; events come from Sofascore
  (`ligat/import_sofascore.py`), and `sync_all.due_matches()` must not ask WhoScored for this league.
* `daylight.css` `--band/--deep/--tint` and `home.css --acc` for #22d3c5.
* **Never in the cross-league views** (the user's rule, 2026-12-22): `"cross": false` in league.json; `tools/build_cross.js`
  and `cross.js` must skip such a league (home page tabs, `cross/<season>.js`, combined rankings and percentiles).
  It keeps its competition card on the home page and its own pages.

## cross: false — where (checked 2026-12-22)
- `tools/build_cross.js` leagues(): add `&& l.cross !== false` to the filter (the only builder of cross/<season>.js and cross_index.js).
- Other per-league tools (roles.py, possession_value.py, live_extra.py) work per competition: Ligat stays in its own pages.
- live_extra.py / possession_value.py chains need event times: skip when the raw file has `_no_event_times` (or leave live_pitch off, which is league.json's default).

## The updater and Ligat (no WhoScored)
- XLIGAT's `ligat/backfill.py` is a no-op (answers RSOCCER_REPORT with asked 0) and `weekly_update.py` imports Sofascore rounds
  from Downloads + rebuilds; nothing contacts WhoScored.
- Still, sync_all `due_matches()` would list every Ligat match without a raw file as "due" each tick (backs off, but noisy, and it counts
  toward the tick's work). Proposal: league.json `"scrape": "manual"` and `due_matches()` returns `(season, [])` for it; health_check.py should
  not alert on Ligat's missing matches either (or alert gently: "round N waiting for the Sofascore save").
