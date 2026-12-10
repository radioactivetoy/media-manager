"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(method, url, body) {
  const r = await fetch(url, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

const state = { cwd: null, items: [], threshold: 0.8, config: {} };

/* ---------- tabs ---------- */
$$(".tab").forEach((b) => b.addEventListener("click", () => {
  $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
  $$(".tabpane").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
  if (b.dataset.tab === "history") loadHistory();
  if (b.dataset.tab === "settings") loadSettings();
}));

/* ---------- folder browser ---------- */
async function browse(path) {
  const data = await api("GET", "/api/browse" + (path ? "?path=" + encodeURIComponent(path) : ""));
  state.cwd = data.path;
  const crumbs = $("#crumbs");
  crumbs.innerHTML = `<a data-path="">Folders</a>` + (data.path ? ` / <span class="mono">${esc(data.path)}</span>` : "");
  if (data.parent) crumbs.innerHTML += `<br><a data-path="${esc(data.parent)}">↑ Up</a>`;
  $$("a", crumbs).forEach((a) => a.addEventListener("click", () => browse(a.dataset.path || null)));
  const ul = $("#dirlist");
  ul.innerHTML = "";
  for (const d of data.dirs) {
    const li = document.createElement("li");
    li.innerHTML = `<span>📁 ${esc(d.name)}</span><span class="count">${d.videos == null ? "" : d.videos + " video" + (d.videos === 1 ? "" : "s")}</span>`;
    li.addEventListener("click", () => browse(d.path));
    ul.appendChild(li);
  }
  for (const v of data.videos) {
    const li = document.createElement("li");
    li.className = "file";
    li.textContent = "🎞 " + v.name;
    ul.appendChild(li);
  }
  $("#scan-btn").disabled = !data.path;
}
$("#scan-btn").addEventListener("click", () => scan(state.cwd));

/* ---------- scanning & matching ---------- */
async function scan(path) {
  const btn = $("#scan-btn");
  btn.disabled = true; btn.textContent = "Scanning…";
  $("#banner").innerHTML = "";
  try {
    const res = await api("POST", "/api/scan", { path });
    state.threshold = res.auto_threshold;
    state.items = res.items.map((it, i) => ({ ...it, idx: i, selected: !!it.match && it.confidence >= res.auto_threshold, overrides: {}, plan: null, result: null }));
    let notes = "";
    for (const e of res.errors) notes += `<div class="note bad">${esc(e)}</div>`;
    for (const a of res.archives) notes += `<div class="note"><b>${esc(a.folder.split("/").pop())}</b>: ${esc(a.note)}</div>`;
    $("#banner").innerHTML = notes;
    $("#empty").hidden = state.items.length > 0;
    if (!state.items.length) $("#empty").innerHTML = "<p>No videos found in this folder.</p>";
    $("#table-wrap").hidden = $("#actionbar").hidden = !state.items.length;
    render();
    await preview(state.items.filter((it) => it.match));
  } catch (e) {
    $("#banner").innerHTML = `<div class="note bad">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false; btn.textContent = "Scan this folder";
  }
}

function guessText(g) {
  if (g.kind === "movie") return `Movie: ${g.title}${g.year ? ` (${g.year})` : ""}${g.part ? ` · part ${g.part}` : ""}`;
  if (g.air_date) return `TV: ${g.title} · aired ${g.air_date}`;
  const eps = (g.episodes || []).map((e) => "E" + String(e).padStart(2, "0")).join("");
  return `TV: ${g.title}${g.year ? ` (${g.year})` : ""} · S${String(g.season ?? 0).padStart(2, "0")}${eps}${g.absolute ? " (absolute number?)" : ""}`;
}

function confClass(c) { return c >= state.threshold ? "hi" : c >= 0.6 ? "mid" : "lo"; }

function jobFor(it) {
  const g = it.guess;
  return {
    path: it.path, kind: it.match.kind, provider: it.match.provider, id: it.match.id,
    season: it.overrides.season ?? g.season, episodes: it.overrides.episodes ?? g.episodes,
    air_date: g.air_date, part: g.part, edition: g.edition, subtitles: it.subtitles, extras: it.extras,
  };
}

function render() {
  const tbody = $("#items tbody");
  const filter = $("#filter").value.toLowerCase();
  tbody.innerHTML = "";
  for (const it of state.items) {
    if (filter && !(it.name + " " + (it.match?.title || "")).toLowerCase().includes(filter)) continue;
    const tr = document.createElement("tr");
    const extras = [];
    if (it.subtitles.length) extras.push(`${it.subtitles.length} subtitle${it.subtitles.length > 1 ? "s" : ""}`);
    if (it.extras.length) extras.push(`${it.extras.length} extra${it.extras.length > 1 ? "s" : ""}`);
    const m = it.match;
    const matchHtml = m
      ? `<div class="match"><img src="${esc(m.poster_url || "")}" alt="" onerror="this.style.visibility='hidden'">
           <div><span class="t">${esc(m.title)}</span> ${m.year ? `(${m.year})` : ""}
           <span class="conf ${confClass(it.confidence)}" title="How sure the automatic match is">${Math.round(it.confidence * 100)}%</span>
           <div class="muted small">${m.kind === "tv" ? "TV show" : "Movie"} · ${esc(m.provider)}</div></div></div>`
      : `<span class="err">${esc(it.error || "No match found")}</span>`;
    let target = "";
    if (it.result) {
      const cls = it.result.status === "done" ? "ok" : it.result.status === "skipped" ? "warn" : "err";
      target = `<div class="status ${cls}">${esc(it.result.status)}</div>` + (it.result.target ? `<div class="mono">${esc(it.result.target)}</div>` : "");
      for (const w of it.result.warnings || []) target += `<div class="warn">${esc(w)}</div>`;
    } else if (it.plan) {
      if (it.plan.ok) {
        target = `<div class="mono">${esc(it.plan.target)}</div>`;
        const n = it.plan.ops.length - 1;
        if (n > 0) target += `<div class="muted small">+ ${n} file${n > 1 ? "s" : ""} (subtitles, .nfo, artwork)</div>`;
        for (const w of it.plan.warnings) target += `<div class="warn">${esc(w)}</div>`;
      } else target = `<div class="err">${esc(it.plan.error)}</div>`;
    }
    const done = it.result?.status === "done";
    tr.innerHTML = `
      <td><input type="checkbox" ${it.selected ? "checked" : ""} ${!m || done ? "disabled" : ""}></td>
      <td class="file"><div class="name">${esc(it.name)}</div><div class="guess">${esc(guessText(it.guess))}</div>${extras.length ? `<div class="muted small">${extras.join(" · ")}</div>` : ""}</td>
      <td>${matchHtml}</td>
      <td class="target">${target}</td>
      <td>${done ? "" : `<button class="change">${m ? "Change" : "Search"}</button>`}</td>`;
    $("input", tr).addEventListener("change", (e) => { it.selected = e.target.checked; updateCount(); });
    $(".change", tr)?.addEventListener("click", () => openMatchDialog(it));
    tbody.appendChild(tr);
  }
  updateCount();
}
$("#filter").addEventListener("input", render);
$("#check-all").addEventListener("change", (e) => { state.items.forEach((it) => { if (it.match && it.result?.status !== "done") it.selected = e.target.checked; }); render(); });
$("#check-confident").addEventListener("click", () => { state.items.forEach((it) => { it.selected = !!it.match && it.confidence >= state.threshold && it.result?.status !== "done"; }); render(); });

function updateCount() {
  const n = state.items.filter((it) => it.selected).length;
  $("#sel-count").textContent = `${n} of ${state.items.length} selected`;
  $("#sort-btn").disabled = $("#preview-btn").disabled = n === 0;
}

async function preview(items) {
  if (!items.length) return;
  const plans = await api("POST", "/api/plan", { jobs: items.map(jobFor) });
  plans.forEach((p, i) => { items[i].plan = p; });
  render();
}
$("#preview-btn").addEventListener("click", () => preview(state.items.filter((it) => it.selected)));

$("#sort-btn").addEventListener("click", async () => {
  const items = state.items.filter((it) => it.selected);
  const mode = $("#mode").value;
  const verb = { move: "Move", hardlink: "Hardlink", copy: "Copy" }[mode];
  if (!confirm(`${verb} ${items.length} item${items.length > 1 ? "s" : ""} into the library?`)) return;
  const btn = $("#sort-btn");
  btn.disabled = true; btn.textContent = "Sorting…";
  try {
    const results = await api("POST", "/api/execute", { jobs: items.map(jobFor), mode });
    results.forEach((r, i) => { items[i].result = r; if (r.status === "done") items[i].selected = false; });
    render();
    if (state.cwd) browse(state.cwd);
  } catch (e) {
    alert(e.message);
  } finally {
    btn.textContent = "Sort selected"; updateCount();
  }
});

/* ---------- manual match dialog ---------- */
let dialogItem = null;
function openMatchDialog(it) {
  dialogItem = it;
  const g = it.guess;
  $("#md-file").textContent = it.path;
  $("#md-kind").value = it.match?.kind || (g.kind === "movie" ? "movie" : "tv");
  $("#md-query").value = g.title;
  $("#md-year").value = g.year || "";
  $("#md-season").value = it.overrides.season ?? g.season ?? "";
  $("#md-episodes").value = (it.overrides.episodes ?? g.episodes ?? []).join(",");
  toggleEpisodeRow();
  $("#md-results").innerHTML = "";
  if (it.candidates?.length && $("#md-kind").value === it.match?.kind) showResults(it.candidates);
  $("#match-dialog").showModal();
  if (!it.candidates?.length) doSearch();
}
function toggleEpisodeRow() { $("#md-episode-row").hidden = $("#md-kind").value !== "tv"; }
$("#md-kind").addEventListener("change", toggleEpisodeRow);
$("#md-search").addEventListener("click", doSearch);
$("#md-query").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doSearch(); } });

async function doSearch() {
  const ul = $("#md-results");
  ul.innerHTML = `<li class="muted">Searching…</li>`;
  try {
    const res = await api("POST", "/api/search", { kind: $("#md-kind").value, query: $("#md-query").value, year: parseInt($("#md-year").value) || null });
    showResults(res);
  } catch (e) {
    ul.innerHTML = `<li class="err">${esc(e.message)}</li>`;
  }
}

function showResults(list) {
  const ul = $("#md-results");
  ul.innerHTML = list.length ? "" : `<li class="muted">Nothing found. Try a shorter title or remove the year.</li>`;
  for (const m of list) {
    const li = document.createElement("li");
    li.innerHTML = `<img src="${esc(m.poster_url || "")}" alt="" onerror="this.style.visibility='hidden'">
      <div><b>${esc(m.title)}</b> ${m.year ? `(${m.year})` : ""} <span class="muted small">${m.kind === "tv" ? "TV" : "Movie"} · ${esc(m.provider)}</span>
      <div class="ov">${esc(m.overview)}</div></div>`;
    li.addEventListener("click", () => choose(m));
    ul.appendChild(li);
  }
}

async function choose(m) {
  const it = dialogItem;
  it.match = m; it.confidence = 1; it.selected = true; it.error = null; it.result = null;
  if (m.kind === "tv") {
    const season = parseInt($("#md-season").value);
    const eps = $("#md-episodes").value.split(/[,\s-]+/).map((x) => parseInt(x)).filter((x) => !isNaN(x));
    it.overrides = { season: isNaN(season) ? undefined : season, episodes: eps.length ? eps : undefined };
  } else it.overrides = {};
  // Season packs: the same pick applies to every other file detected as the same show/movie name.
  const same = state.items.filter((o) => o !== it && o.result?.status !== "done" && o.guess.title.toLowerCase() === it.guess.title.toLowerCase()
    && (o.guess.kind === "movie") === (m.kind === "movie") && !(o.match && o.match.id === m.id && o.confidence >= state.threshold));
  same.forEach((o) => { o.match = m; o.confidence = 1; o.selected = true; o.error = null; o.overrides = {}; });
  $("#match-dialog").close();
  await preview([it, ...same]);
}

/* ---------- history ---------- */
async function loadHistory() {
  const rows = await api("GET", "/api/history");
  const tbody = $("#history tbody");
  tbody.innerHTML = rows.length ? "" : `<tr><td colspan="5" class="muted">Nothing sorted yet.</td></tr>`;
  for (const e of rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td class="small">${new Date(e.time * 1000).toLocaleString()}</td><td>${esc(e.title)}</td><td>${esc(e.mode)}</td>
      <td class="mono">${esc(e.target)}<div class="muted">from ${esc(e.source)}</div></td>
      <td>${e.undone ? `<span class="muted">undone</span>` : `<button>Undo</button>`}</td>`;
    $("button", tr)?.addEventListener("click", async () => {
      if (!confirm(`Undo "${e.title}"?`)) return;
      try {
        const r = await api("POST", `/api/undo/${e.id}`);
        if (r.problems.length) alert(r.problems.join("\n"));
      } catch (err) { alert(err.message); }
      loadHistory();
    });
    tbody.appendChild(tr);
  }
}

/* ---------- settings ---------- */
async function loadSettings() {
  const c = await api("GET", "/api/config");
  state.config = c;
  const f = $("#settings-form");
  for (const el of f.elements) {
    if (!el.name || !(el.name in c)) continue;
    if (el.type === "checkbox") el.checked = !!c[el.name];
    else if (el.name === "source_dirs") el.value = c.source_dirs.join(", ");
    else if (el.name === "tmdb_api_key") { el.value = ""; el.placeholder = c.tmdb_api_key ? "saved (leave empty to keep)" : "not set"; }
    else el.value = c[el.name];
  }
  showProvider(c);
}
$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {};
  for (const el of e.target.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") body[el.name] = el.checked;
    else if (el.type === "number") body[el.name] = parseInt(el.value) || 0;
    else if (el.name === "tmdb_api_key") { if (el.value) body.tmdb_api_key = el.value; }
    else body[el.name] = el.value;
  }
  try {
    await api("PUT", "/api/config", body);
    $("#settings-msg").textContent = "Saved.";
    loadSettings(); browse(null);
  } catch (err) { $("#settings-msg").textContent = err.message; }
});

function showProvider(c) {
  const p = c.provider === "auto" ? (c.tmdb_api_key ? "TMDB" : "TVmaze (TV only; add a TMDB key for movies)") : c.provider;
  $("#provider-badge").textContent = `Metadata: ${p}`;
  $("#mode").value = c.mode;
}

api("GET", "/api/config").then(showProvider).catch(() => {});
browse(null);
