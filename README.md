# XLIGAT — Ligat HaAl data source for RSoccer

Scrapes and builds Ligat HaAl (2026/27) for **RSoccer** (https://rshiri.github.io/RSoccer/, repo RShiri/RSoccer),
the one site for every competition. This repo has no site of its own: RSoccer imports `ligat_dashboard/`.

Same shape as XLALIGA / XEPL / XUCL:

| Folder / file | What it is |
|---|---|
| `ligat/` | the pipeline: FotMob fixtures (`build_schedule.py`), WhoScored scrape (`scrape_range.py`), xG, journal |
| `ligat/schedules/` | `SCHEDULE_<season>.json`, fixtures + results (tracked) |
| `ligat/matches/<season>/` | raw scrapes, ~2 MB each (git-ignored, local only) |
| `ligat_dashboard/` | builders + their output (data, matches_detail, player_lab, team_pages, ...) |
| `ligat_update.py` | fixtures → scrape new ids → every builder |
| `ligat/weekly_update.py` | `ligat_update.py`, then commit + push this repo |
| `league.json` | the competition's config (names, colours, FotMob id 55, WhoScored URL) |
| `xg_core/` ... | the shared calibrated xG / xA / xGOT models |

Nothing here is scheduled on its own: RSoccer's single task (`\RSoccer\RSoccer_Update`,
`tools/sync_all.py --auto`) runs `ligat/weekly_update.py` when a Ligat HaAl match is due, then imports and publishes.

```
py ligat_update.py --no-scrape     # rebuild from what is on disk
py ligat/weekly_update.py          # full update + push
```
