"use strict";
const $ = (id) => document.getElementById(id);
const state = { meta: null, champByName: {}, champById: {}, locks: new Set(), series: null };

async function api(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const res = await fetch(`/api/${path}?${qs}`);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const pct = (x) => `${Math.round(x * 100)}%`;
const record = (w, n) => `${n} game${n === 1 ? "" : "s"}, ${w}W`;

function option(value, label) { const o = document.createElement("option"); o.value = value; o.textContent = label; return o; }

async function init() {
  const meta = await api("meta");
  state.meta = meta;
  for (const c of meta.champions) { state.champByName[c.champion.toLowerCase()] = c.champion_id; state.champById[c.champion_id] = c.champion; }
  $("champList").replaceChildren(...meta.champions.map((c) => option(c.champion, "")));
  const teams = meta.teams.filter((t) => t.games >= 5);
  for (const sel of [$("us"), $("opp")]) sel.replaceChildren(...teams.map((t) => option(t.team_id, `${t.team} (${t.games})`)));
  const pick = (re) => (teams.find((t) => re.test(t.team)) || teams[0]).team_id;
  $("us").value = pick(/^Cloud9/);
  $("opp").value = pick(/^Team Liquid/);
  $("us").onchange = () => loadSeriesList().then(refresh);
  $("opp").onchange = () => loadSeriesList().then(refresh);
  $("oppSide").onchange = refresh;
  for (const input of document.querySelectorAll(".oppFilledRole")) input.onchange = refresh;
  $("halfLife").onchange = refresh;
  $("copyPrep").onclick = copyPrepSheet;
  $("series").onchange = loadSeries;
  $("gameNo").onchange = applyGame;
  $("lockInput").onchange = (e) => {
    const id = state.champByName[e.target.value.trim().toLowerCase()];
    if (id) { state.locks.add(id); e.target.value = ""; renderLocks(); refresh(); }
  };
  $("clearLocks").onclick = () => { state.locks.clear(); renderLocks(); refresh(); };
  await loadSeriesList();
  await refresh();
}

async function loadSeriesList() {
  const { series } = await api("series-list", { team: $("opp").value });
  const us = $("us").value;
  const sorted = [...series.filter((s) => s.teams.some((t) => t.team_id === us)), ...series.filter((s) => !s.teams.some((t) => t.team_id === us))];
  $("series").replaceChildren(option("", "Live (today, nothing locked)"), ...sorted.map((s) =>
    option(s.series_id, `${s.start.slice(0, 10)} ${s.teams.map((t) => t.team).join(" vs ")} (${Object.values(s.score).join("-")}) ${s.event}`)));
  if (state.series) { state.locks.clear(); renderLocks(); }
  state.series = null; $("gameNo").replaceChildren(); $("seriesPanel").hidden = true;
}

async function loadSeries() {
  const id = $("series").value;
  if (!id) { state.series = null; state.locks.clear(); $("gameNo").replaceChildren(); $("seriesPanel").hidden = true; renderLocks(); return refresh(); }
  const s = await api("series", { id });
  state.series = s;
  const other = s.teams.find((t) => t.team_id !== $("opp").value);
  if (other && !s.teams.some((t) => t.team_id === $("us").value)) {
    if ([...$("us").options].some((o) => o.value === other.team_id)) $("us").value = other.team_id;
  }
  $("gameNo").replaceChildren(...s.games.map((g) => option(g.game_number, `Game ${g.game_number}`)));
  renderSeries();
  applyGame();
}

function applyGame() {
  const g = state.series?.games.find((x) => String(x.game_number) === $("gameNo").value);
  state.locks = new Set(g ? g.locked_before : []);
  renderLocks();
  refresh();
}

function renderLocks() {
  $("lockChips").replaceChildren(...[...state.locks].map((id) => {
    const el = document.createElement("span");
    el.className = "chip"; el.textContent = state.champById[id] || id; el.title = "Click to unlock";
    el.onclick = () => { state.locks.delete(id); renderLocks(); refresh(); };
    return el;
  }));
}

function renderSeries() {
  const s = state.series; $("seriesPanel").hidden = false;
  $("seriesGames").innerHTML = s.games.map((g) => `
    <div class="card"><h3>Game ${g.game_number} · patch ${esc(g.patch)} · ${g.locked_before.length} locked</h3>
      ${g.sides.map((sd) => `<div><strong class="${sd.won ? "win" : "loss"}">${esc(sd.team)}</strong> <span class="hint">${sd.side}</span><br>
        <span class="hint">Bans</span> ${sd.bans.map(esc).join(", ")}<br>
        <span class="hint">Picks</span> ${sd.picks.map(esc).join(", ")}</div>`).join("<hr>")}
    </div>`).join("");
}

function currentBoardParams() {
  const g = state.series?.games.find((x) => String(x.game_number) === $("gameNo").value);
  const oppFilledRoles = [...document.querySelectorAll(".oppFilledRole:checked")].map((input) => input.value).join(",");
  return { us: $("us").value, opp: $("opp").value, opp_side: $("oppSide").value, opp_filled_roles: oppFilledRoles, locked: [...state.locks].join(","), half_life: $("halfLife").value, as_of: g ? g.started_at : "" };
}

async function refresh() {
  const params = currentBoardParams();
  const [board, profile] = await Promise.all([api("board", params), api("team", { id: params.opp, as_of: params.as_of, half_life: params.half_life })]);
  renderBoard(board);
  renderProfile(profile);
}

async function copyPrepSheet() {
  const status = $("copyPrepStatus");
  status.textContent = "";
  try {
    const { markdown } = await api("prep", currentBoardParams());
    await navigator.clipboard.writeText(markdown);
    status.textContent = "Copied";
    setTimeout(() => { status.textContent = ""; }, 1800);
  } catch (error) {
    status.textContent = "Copy failed";
  }
}

function renderBoard(b) {
  $("asOf").textContent = `using games before ${b.as_of.slice(0, 10)}`;
  const max = Math.max(...b.ban_suggestions.map((t) => t.score), 0.01);
  const shareHeader = b.opp_side ? "<th>First-phase pick share</th>" : "";
  $("bans").querySelector("thead tr").innerHTML = `
    <th>#</th><th>Champion</th><th>Expected picks</th><th>Most likely player</th>${shareHeader}<th>Evidence</th>`;
  $("bans").querySelector("tbody").innerHTML = b.ban_suggestions.map((t, i) => `
    <tr><td>${i + 1}</td><td><strong>${esc(t.champion)}</strong></td>
      <td>${t.score.toFixed(2)}<div class="bar" style="width:${(100 * t.score) / max}%"></div></td>
      <td>${esc(t.player)} <span class="role">${esc(t.role)}</span> ${pct(t.probability)}</td>
      ${b.opp_side ? `<td>${pct(t.first_phase_pick_share)}</td>` : ""}
      <td>${t.evidence === "personal" ? `${record(t.wins, t.games)}, last ${esc(t.last_played)}` : `<span class="hint">no games on it; strong in the ${esc(t.role)} meta</span>`}</td></tr>`).join("");
  const targets = $("firstPhaseTargets");
  targets.hidden = !b.opp_side;
  targets.innerHTML = b.opp_side ? `<h3>First-phase targets · ${esc(b.opp_side)} side</h3>
    <ol>${b.first_phase_targets.map((t) => `<li><strong>${esc(t.champion)}</strong> <span class="hint">${pct(t.first_phase_pick_share)} first-phase pick share</span></li>`).join("")}</ol>` : "";
  $("oppTitle").textContent = `${b.opp.team}: remaining pools`;
  $("usTitle").textContent = `${b.us.team}: remaining pools`;
  $("oppPlayers").innerHTML = players(b.opp.players);
  $("usPlayers").innerHTML = players(b.us.players);
}

function players(rows) {
  return rows.map((p) => `
    <div class="player"><span class="role">${esc(p.role)}</span><strong>${esc(p.player)}</strong>
      ${p.pool_locked_share >= 0.4 ? `<span class="warn"> · ${pct(p.pool_locked_share)} of recent games locked</span>` : p.pool_locked_share > 0 ? `<span class="hint"> · ${pct(p.pool_locked_share)} locked</span>` : ""}
      <div>${p.locked_comfort.map((e) => `<span class="pill locked" title="${record(e.wins, e.games)}">${esc(e.champion)}</span>`).join("")}
      ${p.available.map((e) => `<span class="pill" title="last ${esc(e.last_played)}">${esc(e.champion)} · ${record(e.wins, e.games)}</span>`).join("")}</div>
    </div>`).join("") || `<p class="hint">No games before this date.</p>`;
}

function renderProfile(p) {
  $("profileTitle").textContent = `${p.team}: tendencies (${record(p.wins, p.games)}, ${p.blue_games} on blue)`;
  const list = (rows, fmt) => `<ol>${rows.map((r) => `<li>${esc(r.champion)} <span class="hint">${fmt(r)}</span></li>`).join("")}</ol>`;
  const ofGames = (r) => `${r.count}/${r.games}`;
  const firstPhase = (side) => {
    const data = p.first_phase_priorities[side];
    const priority = (rows) => list(rows.slice(0, 6), (r) => `${r.count}/${r.games} · ${pct(r.share)}`);
    return `<div class="card"><h3>${side === "blue" ? "Blue" : "Red"}-side first phase (${data.games} games)</h3>
      <p class="hint">Bans (actions 1–6)</p>${priority(data.bans)}
      <p class="hint">Picks (actions 7–12)</p>${priority(data.picks)}</div>`;
  };
  const comfort = p.fearless_depth.comfort_pick_rate_by_game_number;
  const wr = p.win_rate_by_game_number;
  $("profile").innerHTML = `
    ${firstPhase("blue")}
    ${firstPhase("red")}
    <div class="card"><h3>First-phase bans</h3>${list(p.first_phase_bans.slice(0, 6), ofGames)}</div>
    <div class="card"><h3>Opponents ban against them</h3>${list(p.banned_against.slice(0, 6), ofGames)}</div>
    <div class="card"><h3>Most picked</h3>${list(p.picks.slice(0, 6), (r) => `${r.count} picks, ${r.wins}W`)}</div>
    <div class="card"><h3>Fearless depth</h3>
      <p class="hint">Share of picks from each player's top-5 comfort pool, by game in the series</p>
      <ol>${Object.entries(comfort).map(([k, v]) => `<li value="${k}">${pct(v.rate)} <span class="hint">over ${v.games} games · won ${wr[k]?.wins ?? 0}/${wr[k]?.games ?? 0}</span></li>`).join("")}</ol>
      <p class="hint">${p.fearless_depth.series_with_3_plus_games} series went to game 3 or later</p></div>`;
}

init().catch((e) => { document.body.insertAdjacentHTML("afterbegin", `<p class="warn" style="padding:12px 24px">${esc(e.message)}</p>`); });
