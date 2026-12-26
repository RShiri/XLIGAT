# XLIGAT: Ligat HaAl data for RSoccer

The pipeline that collects and builds Ligat HaAl 2026/27 for [RSoccer](https://rshiri.github.io/RSoccer/ligat/), the one
site for all my competitions. This repository has no site of its own: RSoccer imports what `ligat_dashboard/` builds.

**In it:** 105 of 182 matches played, 104 with events (24 December 2026). The other one is a 3-0 with no
line-up and no events, most likely an awarded win.

| Folder or file | What it is |
|---|---|
| `ligat/` | the pipeline: fixtures (`build_schedule.py`), match events (`import_sofascore.py`), assists and shot rules, a journal of the runs |
| `ligat/schedules/` | `SCHEDULE_<season>.json`: every fixture with its result |
| `ligat/matches/<season>/` | raw match files, about 2 MB each (git-ignored, kept on the computer that collects them) |
| `ligat_dashboard/` | the builders and what they write: season data, match pages, player and team pages |
| `ligat_update.py` | fixtures, then new matches, then every builder |
| `league.json` | names, colours and ids: FotMob 127, Sofascore 266, and points taken off by the league |
| `xg_core/`, `xg_core_v3/`, `xgot_core/` | the shared models: expected goals, assists and goals on target |

## Where the data comes from

* **FotMob** (league 127): fixtures, results, kick-off times, positions.
* **Sofascore** (tournament 266): shots, goals, cards, and each player's passes and other actions. One file per round is saved by hand in the
  browser with `ligat/sofascore_saver.js` and read by `ligat/import_sofascore.py`, which writes it in the same shape as the other leagues' files.
* **Not WhoScored**, unlike the other six competitions.

What this source does not have: a time for each pass, tackle or dribble (only shots, goals, cards and substitutions have one), and the
receiver of a pass. So the raw files say `"_no_event_times": true`, RSoccer hides the views that need the order of play, and the league stays out
of comparisons between competitions.

## Tests

```
pip install numpy pandas pytest
python -m pytest -q tests
```

41 tests of the assist and shot rules, the builders, the table order by Israel's rules (goal difference, wins, goals, then the games between the clubs) and the reader of saved pages. They need no raw match files and run on GitHub on every push to
`main` and every pull request.

## Run it

```
py ligat_update.py --no-scrape     # rebuild from what is on disk
py ligat/round_update.py            # what the daily task runs: publish a finished round once its file is saved
py ligat/rounds_due.py              # which rounds are waiting for a file (changes nothing)
```

Nothing is scheduled in this repository. RSoccer's own task for this league runs `ligat/round_update.py` once a day; a round goes on the site two days
after its last match.
