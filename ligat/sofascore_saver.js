/* Save Ligat HaAl matches from Sofascore, in YOUR browser, for ligat/import_sofascore.py.
 *
 * How: open https://www.sofascore.com in Chrome, press F12, open Console, paste this whole file, press Enter.
 * It asks which rounds (e.g. "15" or "1-15"); for every finished match in them it reads what the match page
 * itself shows (line-ups, incidents, shot map, stats, momentum, average positions, each player's actions)
 * and downloads one file per round: ligat_<season>_r<round>.json (Downloads folder).
 * Then: py ligat/import_sofascore.py --season 2026-27 --dir "%USERPROFILE%\Downloads"
 * It waits WAIT ms between requests (about 35 per match, a round takes ~4 minutes).
 * Playoff rounds (27+) are read from the championship / relegation stages by themselves.
 */
(async () => {
  const UT = 266, WAIT = 900, API = "https://www.sofascore.com/api/v1";
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const get = async path => {
    await sleep(WAIT);
    const r = await fetch(API + path, { credentials: "include" });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(r.status + " " + path);
    return r.json();
  };
  const seasons = (await get(`/unique-tournament/${UT}/seasons`)).seasons;
  const season = seasons[0];
  const ask = prompt(`Ligat HaAl ${season.year}: which rounds? (e.g. 15 or 1-15)`, "");
  if (!ask) return;
  const [a, b] = ask.split("-").map(Number);
  const rounds = []; for (let r = a; r <= (b || a); r++) rounds.push(r);
  const slugs = ["", "/slug/championship-round", "/slug/relegation-round"];

  for (const rnd of rounds) {
    const events = [];
    for (const sl of slugs) {
      const j = await get(`/unique-tournament/${UT}/season/${season.id}/events/round/${rnd}${sl}`);
      for (const e of (j && j.events) || []) if (!events.some(x => x.id === e.id)) events.push(e);
      if (rnd <= 26) break;
    }
    const out = { source: "sofascore", season: season.year, season_id: season.id, round: rnd,
                  saved_at: new Date().toISOString(), matches: [] };
    for (const e of events) {
      if (!e.status || e.status.type !== "finished") continue;
      const id = e.id, m = { id, event: e };
      for (const k of ["incidents", "lineups", "shotmap", "statistics", "graph", "average-positions"]) {
        try { m[k] = await get(`/event/${id}/${k}`); } catch (err) { m[k] = { error: String(err) }; }
      }
      m.actions = {};
      for (const side of ["home", "away"]) {
        for (const p of ((m.lineups || {})[side] || {}).players || []) {
          if (!(p.statistics || {}).minutesPlayed) continue;
          try { m.actions[p.player.id] = await get(`/event/${id}/player/${p.player.id}/rating-breakdown`); }
          catch (err) { m.actions[p.player.id] = { error: String(err) }; }
        }
      }
      out.matches.push(m);
      console.log(`round ${rnd}: ${e.homeTeam.name} - ${e.awayTeam.name} saved`);
    }
    const blob = new Blob([JSON.stringify(out)], { type: "application/json" });
    const a2 = document.createElement("a");
    a2.href = URL.createObjectURL(blob);
    a2.download = `ligat_${season.year.replace("/", "-")}_r${rnd}.json`;
    document.body.appendChild(a2); a2.click(); a2.remove();
    console.log(`round ${rnd}: ${out.matches.length} matches -> ${a2.download}`);
  }
  console.log("done");
})();
