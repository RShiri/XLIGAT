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
