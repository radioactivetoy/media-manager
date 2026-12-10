"use strict";
{
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n) => String(n ?? 0).padStart(2, "0");

async function api(method, url, body) {
  const r = await fetch(url, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  if (r.status === 401 && !url.startsWith("/api/auth")) { location.href = "/login"; throw new Error("Signed out"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3200);
}

const state = { cwd: null, items: [], threshold: 0.8, config: {}, sites: { sites: [] }, filter: "all", roots: [] };

function posterUrl(m, title) {
  if (!m) return "";
  return `/api/poster?provider=${encodeURIComponent(m.provider)}&url=${encodeURIComponent(m.poster_url || "")}&title=${encodeURIComponent(title || m.title || "")}`;
}
function siteLabel(id) { return (state.sites.sites.find((s) => s.id === id) || { label: id }).label; }

/* ---------- navigation ---------- */
$$(".nav").forEach((b) => b.addEventListener("click", () => showPage(b.dataset.page)));
function showPage(name) {
  const leaving = $(".page.active")?.id;
  if (leaving === "page-settings" && name !== "settings" && $("#settings-form").classList.contains("dirty")
      && !confirm("Your settings changes are not saved. Leave without saving?")) return;
  if (leaving === "page-settings") settingsDirty(false);
  $$(".nav").forEach((x) => x.classList.toggle("active", x.dataset.page === name));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + name));
  if (name === "history") loadHistory();
  if (name === "jobs") pollJobs();
  if (name === "settings") loadSettings();
  if (name === "health") loadHealth();
}
$("#logout").addEventListener("click", async () => { await api("POST", "/api/auth/logout"); location.href = "/login"; });

/* ---------- paths (work with / and \ so Windows paths display right) ---------- */
const splitPath = (p) => String(p || "").split(/[\\/]+/).filter(Boolean);
const baseName = (p) => splitPath(p).pop() || p;
function dirUp(p, levels) {
  let s = String(p || "");
  for (let i = 0; i < levels; i++) s = s.replace(/[\\/][^\\/]*$/, "");
  return s;
}

/* ---------- folder tree ---------- */
const ICON_CARET = `<svg width="12" height="12" viewBox="0 0 12 12"><path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>`;
const ICON_KIND = {
  unsorted: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 3h6l1-3h5"/></svg>`,
  movies: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/></svg>`,
  tv: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="6" width="18" height="12" rx="2"/><path d="M8 21h8M9 2l3 4 3-4"/></svg>`,
};
const KIND_LABEL = { unsorted: "Unsorted", movies: "Movies", tv: "TV shows" };
const ICON_RESCAN = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/></svg>`;
const ICON_FOLDER = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h6l2 2h10v11H3z"/></svg>`;
const ICON_FILM = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 9.5v5l4-2.5z" fill="currentColor"/></svg>`;
const treeCache = new Map();  // path -> browse() answer
const expanded = new Set();

async function listing(path) {
  const key = path || "";
  if (!treeCache.has(key)) treeCache.set(key, await api("GET", "/api/browse" + (path ? "?path=" + encodeURIComponent(path) : "")));
  return treeCache.get(key);
}

async function buildTree() {
  const roots = await listing(null);
  state.roots = roots.dirs.filter((d) => !d.missing);
  const ul = $("#tree");
  ul.innerHTML = "";
  for (const d of state.roots) ul.appendChild(await treeNode(d));
  if (!state.cwd && state.roots.length) selectFolder(state.roots[0].path);
}

async function treeNode(d) {
  const li = document.createElement("li");
  li.setAttribute("role", "treeitem");
  const row = document.createElement("div");
  row.className = "trow" + (d.path === state.cwd ? " sel" : "") + (d.scanned ? " scanned" : "");
  row.dataset.path = d.path;
  row.title = d.kind ? `${KIND_LABEL[d.kind]}: ${d.path}` : d.path;
  const open = expanded.has(d.path);
  row.innerHTML = `<button class="caret ${d.has_dirs === false && !d.videos ? "none" : ""} ${open ? "open" : ""}" aria-label="Expand">${ICON_CARET}</button>
    <span class="ticon ${d.kind ? "k-" + d.kind : ""}">${ICON_KIND[d.kind] || ICON_FOLDER}</span><span class="tname">${esc(d.name)}</span><span class="tcount">${d.videos == null ? "" : d.videos}</span><button class="trescan" title="Scanned before: click to look this folder up again on the sites (keeps what you picked with Change)" aria-label="Look up folder again">${ICON_RESCAN}</button>${d.kind ? "" : `<button class="tign" title="Ignore this folder: not scanned or shown until you return it" aria-label="Ignore folder">⊘</button>`}`;
  li.appendChild(row);
  $(".caret", row).addEventListener("click", async (e) => { e.stopPropagation(); await toggle(d.path, li); });
  row.addEventListener("click", () => selectFolder(d.path));
  $(".trescan", row).addEventListener("click", async (e) => {
    e.stopPropagation();
    if (state.cwd !== d.path) await selectFolder(d.path);
    folderResults.delete(d.path);
    await scan(d.path, { refresh: true });
  });
  $(".tign", row)?.addEventListener("click", async (e) => {
    e.stopPropagation();
    const inside = state.cwd && (state.cwd === d.path || state.cwd.startsWith(d.path + "/") || state.cwd.startsWith(d.path + "\\"));
    if (inside) { state.cwd = dirUp(d.path, 1); }
    await ignorePaths([d.path]);
    if (inside) { folderResults.delete(state.cwd); await selectFolder(state.cwd); }
  });
  if (open) await fillChildren(li, d.path);
  return li;
}

async function fillChildren(li, path) {
  li.querySelector(":scope > ul")?.remove();
  const data = await listing(path);
  const ul = document.createElement("ul");
  ul.setAttribute("role", "group");
  const showEmpty = $("#show-empty").checked;
  for (const c of data.dirs) if (showEmpty || c.videos == null || c.videos > 0) ul.appendChild(await treeNode(c));
  for (const v of data.videos.slice(0, 40)) {
    const leaf = document.createElement("li");
    leaf.innerHTML = `<div class="tleaf" title="${esc(v.name)}"><span></span><span class="ticon">${ICON_FILM}</span><span>${esc(v.name)}</span></div>`;
    ul.appendChild(leaf);
  }
  if (data.videos.length > 40) { const m = document.createElement("li"); m.className = "tmore"; m.textContent = `+ ${data.videos.length - 40} more videos`; ul.appendChild(m); }
  li.appendChild(ul);
}

async function toggle(path, li) {
  const caret = li.querySelector(":scope > .trow .caret");
  if (expanded.has(path)) { expanded.delete(path); li.querySelector(":scope > ul")?.remove(); caret.classList.remove("open"); }
  else { expanded.add(path); caret.classList.add("open"); await fillChildren(li, path); }
}

async function selectFolder(path) {
  const changed = state.cwd !== path;
  const prevCwd = state.cwd, prevState = { items: state.items, threshold: state.threshold, notes: $("#notes").innerHTML, ignored: state.ignored, archives: state.archives };
  state.cwd = path;
  $$(".trow").forEach((r) => r.classList.toggle("sel", r.dataset.path === path));
  const data = await listing(path);
  const title = data.name || baseName(path);
  $("#folder-title").textContent = title;
  $("#folder-title").title = path;
  const crumbs = $("#crumbs");
  crumbs.innerHTML = "";
  const trail = (data.crumbs || []).slice(0, -1);
  trail.forEach((c, i) => {
    const b = document.createElement("button"); b.textContent = c.name; b.title = c.path; b.onclick = () => revealFolder(c.path);
    const sep = document.createElement("span"); sep.className = "sep"; sep.textContent = "›";
    crumbs.append(b, sep);
  });
  const total = data.total_videos ?? (data.dirs.reduce((n, d) => n + (d.videos || 0), 0) + data.videos.length);
  const n = document.createElement("span");
  n.className = "cnt";
  n.textContent = `${total} video${total === 1 ? "" : "s"} here and below`;
  crumbs.appendChild(n);
  $("#scan-btn").disabled = false;
  // Keep what is on screen for a quick return, unless some of it was sorted (then the server rescans what is left).
  if (changed && prevCwd && prevState.items.length && !prevState.items.some((it) => it.result?.status === "done")) folderResults.set(prevCwd, prevState);
  else if (changed && prevCwd) folderResults.delete(prevCwd);
  if (changed && folderResults.has(path)) {
    // Back to a folder scanned in this visit: show it as it was left.
    const kept = folderResults.get(path);
    state.items = kept.items; state.threshold = kept.threshold; state.ignored = kept.ignored || []; state.archives = kept.archives || [];
    $("#notes").innerHTML = kept.notes;
    showScanResults();
  } else if (changed && data.scanned) {
    // Scanned before (another visit): the server remembers the matches, so this is quick and needs no sites.
    $("#recursive").checked = data.scanned.recursive;
    state.items = []; state.ignored = []; state.archives = [];
    scan(path);
  } else if (changed || !state.items.length) {
    // A new folder starts clean: the old results would only confuse.
    state.items = []; state.ignored = []; state.archives = [];
    $("#results-area").hidden = $("#toolbar2").hidden = $("#searchbar").hidden = true;
    $("#notes").innerHTML = "";
    $("#empty-state").hidden = false;
    $("#empty-state").innerHTML = total
      ? `<h2>Press Scan to look up ${total} video${total === 1 ? "" : "s"}</h2><p>Each one is recognised from its name and looked up on your metadata sites. You check the matches here; nothing moves until you press Sort selected.</p>`
      : `<h2>No videos in ${esc(title)}</h2><p>Pick another folder in the tree.</p>`;
  }
  // Open the selected folder in the tree so its subfolders are visible.
  const row = $$(".trow").find((r) => r.dataset.path === path);
  if (row && !expanded.has(path) && (data.dirs.length || data.videos.length)) await toggle(path, row.parentElement);
}

async function revealFolder(path) {
  // Expand every ancestor (from the breadcrumb) so the node exists, then select it.
  const data = await listing(path);
  for (const c of data.crumbs || []) expanded.add(c.path);
  expanded.delete(path);
  await buildTree();
  await selectFolder(path);
}

async function refreshTree() {
  treeCache.clear();
  await buildTree();
  if (state.cwd) await selectFolder(state.cwd);
}
$("#scan-btn").addEventListener("click", () => scan(state.cwd));
$("#show-empty").addEventListener("change", refreshTree);
$("#site-pill").addEventListener("click", () => showPage("settings"));

/* ---------- scan ---------- */
/* Results of folders already scanned stay in memory while the page is open, and in the server's cache
   (/config/cache.db) across reloads and restarts. Nothing is written to the media folders until you sort. */
const folderResults = new Map();
function keepFolder() {
  if (state.cwd && state.items.length) folderResults.set(state.cwd, { items: state.items, threshold: state.threshold, notes: $("#notes").innerHTML, ignored: state.ignored, archives: state.archives });
}
function showScanResults() {
  const any = state.items.length > 0 || (state.ignored || []).length > 0 || (state.archives || []).length > 0;
  if (!state.items.length && !(state.archives || []).length && state.filter !== "ignored" && any) { state.filter = "ignored"; $$(".filter").forEach((x) => x.classList.toggle("active", x.dataset.f === "ignored")); }
  if (state.filter === "ignored" && !(state.ignored || []).length) { state.filter = "all"; $$(".filter").forEach((x) => x.classList.toggle("active", x.dataset.f === "all")); }
  $("#empty-state").hidden = any;
  $("#results-area").hidden = !any;
  $("#toolbar2").hidden = $("#searchbar").hidden = !any;
  render();
}

async function scan(path, { refresh = false } = {}) {
  const btn = $("#scan-btn");
  btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${refresh ? "Looking up" : "Scanning"}`;
  $("#notes").innerHTML = "";
  try {
    const res = await api("POST", "/api/scan", { path, recursive: $("#recursive").checked, refresh });
    if (state.cwd !== path) return;  // the user moved on; the server cache still has it
    state.threshold = res.auto_threshold;
    state.ignored = res.ignored || [];
    state.items = res.items.map((it, i) => ({ ...it, idx: i,
      selected: it.selected ?? (!!it.match && it.confidence >= res.auto_threshold && !it.in_library),
      overrides: it.overrides || {}, plan: null, result: null }));
    lastSavedSel = selSignature();
    let notes = "";
    for (const e of res.errors) notes += `<div class="note bad">${esc(e)}</div>`;
    state.archives = res.archives || [];  // shown as greyed rows in the results, not as a banner
    $("#notes").innerHTML = notes;
    if (!state.items.length) $("#empty-state").innerHTML = `<h2>No videos here</h2><p>${$("#recursive").checked ? "Nothing found in this folder or below it." : "Turn on Include subfolders to look deeper."}</p>`;
    showScanResults();
    const tc = treeCache.get(path); if (tc) tc.scanned = { recursive: $("#recursive").checked };
    $$(".trow").find((r) => r.dataset.path === path)?.classList.add("scanned");
    keepFolder();
    await preview(state.items.filter((it) => it.match));
    loadMediaInfo(state.items);
  } catch (e) {
    $("#notes").innerHTML = `<div class="note bad">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false; btn.textContent = "Scan";
  }
}

/* ---------- languages, in order of preference ---------- */
const LANGUAGES = {
  "en-US": "English (US)", "en-GB": "English (UK)", "es-ES": "Español (España)", "es-MX": "Español (Latinoamérica)",
  "ca-ES": "Català", "fr-FR": "Français", "de-DE": "Deutsch", "it-IT": "Italiano", "pt-PT": "Português (Portugal)",
  "pt-BR": "Português (Brasil)", "nl-NL": "Nederlands", "sv-SE": "Svenska", "da-DK": "Dansk", "no-NO": "Norsk",
  "fi-FI": "Suomi", "pl-PL": "Polski", "cs-CZ": "Čeština", "hu-HU": "Magyar", "ro-RO": "Română", "el-GR": "Ελληνικά",
  "tr-TR": "Türkçe", "ru-RU": "Русский", "he-IL": "עברית", "ar-SA": "العربية", "ja-JP": "日本語", "ko-KR": "한국어",
  "zh-CN": "中文 (简体)", "zh-TW": "中文 (繁體)",
};
let langs = [];
function drawLangs() {
  $("#f-lang").value = langs.join(",");
  $("#lang-list").innerHTML = langs.map((l, i) => `<li data-i="${i}"><span>${esc(LANGUAGES[l] || l)} <span class="muted small">${esc(l)}</span></span>
    <button type="button" class="btn ghost up" ${i ? "" : "disabled"} aria-label="Move up">↑</button>
    <button type="button" class="btn ghost down" ${i < langs.length - 1 ? "" : "disabled"} aria-label="Move down">↓</button>
    <button type="button" class="btn ghost rm" ${langs.length > 1 ? "" : "disabled"} aria-label="Remove">✕</button></li>`).join("");
  $("#lang-add").innerHTML = `<option value="">Add a language…</option>` + Object.entries(LANGUAGES).filter(([k]) => !langs.includes(k))
    .map(([k, v]) => `<option value="${k}">${esc(v)} (${k})</option>`).join("");
  $$("#lang-list li").forEach((li) => {
    const i = +li.dataset.i;
    $(".up", li).addEventListener("click", () => { [langs[i - 1], langs[i]] = [langs[i], langs[i - 1]]; drawLangs(); });
    $(".down", li).addEventListener("click", () => { [langs[i + 1], langs[i]] = [langs[i], langs[i + 1]]; drawLangs(); });
    $(".rm", li).addEventListener("click", () => { langs.splice(i, 1); drawLangs(); });
  });
}
$("#lang-add").addEventListener("change", (e) => { if (e.target.value) { langs.push(e.target.value); drawLangs(); } });

/* ---------- naming presets ---------- */
async function loadPresets() {
  state.presets = await api("GET", "/api/presets");
  const P = state.presets, opt = (p, sel) => `<option value="${esc(p.id)}" ${p.id === sel ? "selected" : ""}>${esc(p.name)}</option>`;
  const lay = $("#layout"), cur = lay.value;
  const activeName = [...P.builtin, ...P.custom].find((p) => p.id === P.active)?.name || "your Settings";
  lay.innerHTML = `<option value="">Naming: ${esc(activeName)}</option><optgroup label="Presets">${P.builtin.map((p) => opt(p, cur)).join("")}</optgroup>`
    + (P.custom.length ? `<optgroup label="My presets">${P.custom.map((p) => opt(p, cur)).join("")}</optgroup>` : "");
  fillPresetSelect(P.active);
}
function fillPresetSelect(sel) {
  const P = state.presets, opt = (p) => `<option value="${esc(p.id)}" ${p.id === sel ? "selected" : ""}>${esc(p.name)}</option>`;
  $("#f-preset").innerHTML = `<optgroup label="Presets">${P.builtin.map(opt).join("")}</optgroup>`
    + (P.custom.length ? `<optgroup label="My presets">${P.custom.map(opt).join("")}</optgroup>` : "")
    + `<option value="" ${sel ? "" : "selected"}>Edited by hand</option>`;
  presetChosen(false);
}
const findPreset = (id) => [...(state.presets?.builtin || []), ...(state.presets?.custom || [])].find((p) => p.id === id);
function presetChosen(fill) {
  const p = findPreset($("#f-preset").value);
  if (p && fill) { $("#f-mt").value = p.movie; $("#f-et").value = p.episode; }
  $("#preset-desc").textContent = p?.description || (p ? "Your own preset." : "Your own naming. Save it as a preset to reuse it.");
  $("#delete-preset").hidden = !state.presets?.custom.some((c) => c.id === $("#f-preset").value);
  namingPreview();
}
let previewTimer;
function namingPreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    const r = await api("POST", "/api/naming/preview", { movie_template: $("#f-mt").value, episode_template: $("#f-et").value }).catch(() => null);
    if (!r) return;
    $("#naming-preview").innerHTML = ["movie", "episode"].map((k) => r[k].ok
      ? `<div class="mono">${esc(r[k].path)}</div>` : `<div class="bad">${esc(r[k].error)}</div>`).join("");
  }, 250);
}
$("#f-preset").addEventListener("change", () => presetChosen(true));
["#f-mt", "#f-et"].forEach((s) => $(s).addEventListener("input", () => {
  const p = findPreset($("#f-preset").value);
  if (p && (p.movie !== $("#f-mt").value || p.episode !== $("#f-et").value)) $("#f-preset").value = "";
  presetChosen(false);
}));
$("#save-preset").addEventListener("click", async () => {
  const name = prompt("Name for this preset", "")?.trim();
  if (!name) return;
  const custom = [...state.presets.custom.filter((c) => c.name !== name), { name, movie: $("#f-mt").value, episode: $("#f-et").value }];
  try {
    await api("PUT", "/api/config", { custom_presets: custom });
    await loadPresets();
    const saved = state.presets.custom.find((c) => c.name === name);
    fillPresetSelect(saved.id);
    toast(`Saved "${name}". Press Save settings to make it the default.`);
  } catch (e) { toast(e.message); }
});
$("#delete-preset").addEventListener("click", async () => {
  const id = $("#f-preset").value, p = findPreset(id);
  if (!p || !confirm(`Delete the preset "${p.name}"?`)) return;
  try {
    await api("PUT", "/api/config", { custom_presets: state.presets.custom.filter((c) => c.id !== id) });
    await loadPresets();
    fillPresetSelect("");
  } catch (e) { toast(e.message); }
});
$("#layout").addEventListener("change", () => {
  const items = state.items.filter((x) => x.match && open_(x));
  items.forEach((x) => (x.plan = null));
  render();
  preview(items);
});

/* ---------- video details read from the files ---------- */
async function loadMediaInfo(items) {
  if (state.config.read_media_info === false) return;
  const scanId = state.items;
  for (let i = 0; i < items.length; i += 20) {
    const chunk = items.slice(i, i + 20).filter((x) => !x.media);
    if (!chunk.length) continue;
    try {
      const res = await api("POST", "/api/mediainfo", { paths: chunk.map((x) => x.path) });
      if (state.items !== scanId) return;  // a new scan started
      chunk.forEach((x) => { x.media = res[x.path]; });
      render();
    } catch { return; }
  }
}
function mediaBadges(it) {
  const b = it.media?.badges;
  return b?.length ? `<span class="mbadges">${b.map((x) => `<span class="mb">${esc(x)}</span>`).join("")}</span>` : "";
}
function groupBadges(g) {
  // the same for every file of the title (e.g. a season pack): show once on the title row
  const sets = g.items.map((i) => (i.media?.badges || []).join("|"));
  return sets[0] && sets.every((s) => s === sets[0]) ? mediaBadges(g.items[0]) : "";
}
function fmtDuration(s) { return s ? (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : `${Math.round(s / 60)} min`) : ""; }
function fmtSize(n) { return n >= 1e9 ? (n / 1e9).toFixed(2) + " GB" : (n / 1e6).toFixed(0) + " MB"; }
function mediaSection(it) {
  const m = it.media;
  if (!m) return "";
  if (m.error) return `<div><h4>Video file</h4><div class="muted small">${esc(m.error)}</div></div>`;
  const v = m.video || {};
  const rows = [
    ["File", `${m.container || ""} · ${fmtSize(m.size)}${m.duration ? " · " + fmtDuration(m.duration) : ""}`],
    v.codec ? ["Video", [v.codec, v.width && `${v.width}×${v.height}`, m.resolution, v.hdr, v.bit_depth && `${v.bit_depth}-bit`, v.fps && `${(+v.fps || 0).toFixed(3).replace(/\.?0+$/, "")} fps`].filter(Boolean).join(" · ")] : null,
    ...m.audio.map((a, i) => [i ? "" : "Audio", [a.language && a.language.toUpperCase(), a.codec, a.channels, a.title, a.default && "default"].filter(Boolean).join(" · ")]),
    ...m.subtitles.map((s, i) => [i ? "" : "Subtitles", [s.language && s.language.toUpperCase(), s.codec, s.forced && "forced", s.title].filter(Boolean).join(" · ") + " (inside the file)"]),
    it.subtitles.length ? ["", `${it.subtitles.length} subtitle file${it.subtitles.length > 1 ? "s" : ""} next to the video`] : null,
  ].filter(Boolean);
  return `<div><h4>Video file</h4><dl class="facts">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>`;
}

function jobFor(it) {
  const g = it.guess;
  return {
    path: it.path, kind: it.match.kind, provider: it.match.provider, id: it.match.id,
    season: it.overrides.season ?? g.season, episodes: it.overrides.episodes ?? g.episodes,
    air_date: g.air_date, part: g.part, edition: g.edition, subtitles: it.subtitles, extras: it.extras,
    refresh: !!it.in_library,  // already in the library: overwrite its .nfo and pictures (undo restores them)
    library: (it.match.kind === "movie" ? $("#lib-movies") : $("#lib-tv")).value || undefined,
    preset: $("#layout").value || undefined,
  };
}

async function preview(items) {
  for (let i = 0; i < items.length; i += 40) {
    const chunk = items.slice(i, i + 40);
    const plans = await api("POST", "/api/plan", { jobs: chunk.map(jobFor) });
    plans.forEach((p, j) => {
      const it = chunk[j];
      it.plan = p;
      // Sites without pictures (Trakt, OMDb...) get the poster found elsewhere (Fanart.tv, TMDB) or the user's pick.
      if (p.ok && p.poster && it.match && it.match.poster_url !== p.poster) it.match = { ...it.match, poster_url: p.poster };
    });
    render();
  }
}

/* ---------- grouping + rendering ---------- */
function groups() {
  const map = new Map();
  for (const it of state.items) {
    const key = it.match ? `${it.match.provider}:${it.match.kind}:${it.match.id}` : `none:${it.guess.kind}:${it.guess.title.toLowerCase()}`;
    if (!map.has(key)) map.set(key, { key, items: [], match: it.match });
    map.get(key).items.push(it);
  }
  for (const g of map.values()) {
    g.items.sort((a, b) => (a.guess.season ?? 0) - (b.guess.season ?? 0) || (a.guess.episodes?.[0] ?? 0) - (b.guess.episodes?.[0] ?? 0) || (a.guess.part ?? 0) - (b.guess.part ?? 0) || a.name.localeCompare(b.name));
    g.conf = Math.min(...g.items.map((i) => i.confidence));
    g.done = g.items.every((i) => i.result?.status === "done");
    g.inLibrary = !g.done && g.items.every((i) => i.in_library && i.match?.provider === "local" && !i.result);
    g.status = g.done || g.inLibrary ? "done" : !g.match ? "none" : g.conf >= state.threshold ? "ready" : "check";
    g.title = g.match ? g.match.title : g.items[0].guess.title;
  }
  return [...map.values()].sort((a, b) => a.title.localeCompare(b.title));
}

function libRel(path) {
  // Show a library path with the library's own name in front, e.g. "Kids movies/Up (2009)/Up (2009).mkv".
  const f = (state.config?.folders || []).filter((x) => path === x.path || path.startsWith(x.path.replace(/[\\/]$/, "") + "/") || path.startsWith(x.path.replace(/[\\/]$/, "") + "\\"))
    .sort((a, b) => b.path.length - a.path.length)[0];
  return f ? f.name + path.slice(f.path.replace(/[\\/]$/, "").length) : path;
}
/* With one library of a kind it is used; with several, the sort waits until you choose one. */
function fillLibraries() {
  const c = state.config;
  for (const [kind, sel] of [["movies", $("#lib-movies")], ["tv", $("#lib-tv")]]) {
    const libs = (c.folders || []).filter((f) => f.kind === kind);
    const cur = sel.value;
    sel.hidden = libs.length < 2;
    sel.innerHTML = `<option value="">${kind === "movies" ? "Movies to…" : "TV shows to…"}</option>` + libs.map((f) => `<option value="${esc(f.path)}">${esc(f.name)}</option>`).join("");
    sel.value = libs.some((f) => f.path === cur) ? cur : "";
  }
}
["#lib-movies", "#lib-tv"].forEach((s) => $(s).addEventListener("change", () => {
  const kind = s === "#lib-movies" ? "movie" : "tv";
  const items = state.items.filter((x) => x.match?.kind === kind && open_(x));
  items.forEach((x) => (x.plan = null));
  render();
  preview(items);
}));

function fileLabel(it) {
  const g = it.guess, ov = it.overrides;
  if (it.match?.kind === "tv" || (!it.match && g.kind === "episode")) {
    const eps = ov.episodes ?? g.episodes ?? [];
    if (g.air_date && !eps.length) return g.air_date;
    return `S${pad(ov.season ?? g.season)}${eps.map((e) => "E" + pad(e)).join("")}`;
  }
  return g.part ? `Part ${g.part}` : "";
}

/* ---------- views: list | details | posters ---------- */
const VIEWS = ["list", "details", "posters"];
state.view = VIEWS.includes(localStorage.getItem("mm.view")) ? localStorage.getItem("mm.view") : "list";
const openGroups = new Set();  // group keys expanded in list view

function render() {
  const all = groups();
  const counts = { all: all.length, ready: 0, check: 0, none: 0, done: 0, ignored: (state.ignored || []).length };
  all.forEach((g) => counts[g.status]++);
  for (const k in counts) $("#c-" + k).textContent = counts[k];
  $('.filter[data-f="ignored"]').hidden = !counts.ignored && state.filter !== "ignored";
  if (state.filter === "ignored") { renderIgnored(); updateCount(); return; }
  const q = $("#search-filter").value.toLowerCase();
  const shown = all.filter((g) => (state.filter === "all" || g.status === state.filter) && (!q || (g.title + " " + g.items.map((i) => i.name).join(" ")).toLowerCase().includes(q)));
  $$(".vbtn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === state.view)));
  const multi = all.filter((g) => g.items.length > 1);
  $("#expand-all").hidden = state.view !== "list" || !multi.length;
  $("#expand-all").textContent = multi.length && multi.every((g) => openGroups.has(g.key)) ? "Collapse all" : "Expand all";
  const wall = $("#wall");
  wall.className = "view-" + state.view;
  wall.innerHTML = "";
  const arcs = state.filter === "all" ? (state.archives || []).filter((a) => !q || baseName(a.folder).toLowerCase().includes(q)) : [];
  if (!shown.length && !arcs.length) wall.innerHTML = `<div class="empty-state">${q ? `Nothing matches “${esc(q)}”.` : "Nothing in this view."}</div>`;
  else if (state.view === "list") { renderList(wall, shown); arcs.forEach((a) => wall.appendChild(archiveRow(a))); }
  else { for (const g of shown) wall.appendChild(state.view === "posters" ? posterTile(g) : card(g)); arcs.forEach((a) => wall.appendChild(archiveTile(a))); }
  updateCount();
}

/* ---------- compressed releases: listed so you know they are there, but they can't be sorted until extracted */
const ICON_ARCHIVE = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v11h14V9M10 13h4"/></svg>`;
const extracting = new Set();  // folders with an extract job waiting or running
function extractBtn(a) {
  const zipOnly = a.files.every((f) => /\.zip$/i.test(f));
  const can = state.config.extract_tool || zipOnly;
  if (extracting.has(a.folder)) return `<button class="btn ghost" disabled><span class="spinner"></span> Extracting</button>`;
  return `<button class="btn ghost extract" ${can ? "" : "disabled"} title="${can ? "Unpack it next to the archive (the archive is kept), then scan again" : "No unpacking program on this computer: install 7-Zip or unrar (the Docker image has them)"}">Extract</button>`;
}
function wireExtract(el, a) {
  $(".extract", el)?.addEventListener("click", async (e) => {
    e.stopPropagation();
    try {
      const job = await api("POST", "/api/extract", { folder: a.folder });
      extracting.add(a.folder); render();
      tracked.set(job.id, { onDone: async (j) => {
        extracting.delete(a.folder);
        const r = j.results[0];
        if (r?.status === "done") {
          toast(`${baseName(a.folder)}: ${r.title}. Scanning again.`);
          treeCache.clear(); folderResults.delete(state.cwd);
          if (state.cwd) await scan(state.cwd);
        } else { toast(`${baseName(a.folder)}: ${(r?.warnings || [j.error || "failed"]).join(" ")}`); render(); }
      } });
      pollJobs();
    } catch (err) { toast(err.message); }
  });
}
function archiveNote(a) { return `Compressed (${a.files.length} file${a.files.length > 1 ? "s" : ""}): extract it, then scan again`; }
function archiveRow(a) {
  const grp = document.createElement("div");
  grp.className = "lgroup archive";
  grp.innerHTML = `<div class="lrow lmain" title="${esc(a.files.join(", "))}">
    <span><input type="checkbox" disabled aria-label="Can't be sorted until extracted"></span><span></span>
    <span class="lthumb empty">${ICON_ARCHIVE}</span>
    <span class="ltitle"><b>${esc(baseName(a.folder))}</b><span class="lsub">${esc(archiveNote(a))}</span></span>
    <span class="lc-site"></span><span><span class="chip warn">Extract first</span></span>
    <span class="lc-dest mono" title="${esc(a.folder)}">${esc(libRel(a.folder))}</span><span class="lact">${extractBtn(a)}</span></div>`;
  wireExtract(grp, a);
  return grp;
}
function archiveTile(a) {
  const el = document.createElement("article");
  el.className = state.view === "posters" ? "ptile archive" : "card archive";
  el.innerHTML = state.view === "posters"
    ? `<div class="pimg"><div class="pposter empty">${ICON_ARCHIVE}</div><div class="pstatus"><span class="chip warn">Extract first</span></div></div><div class="pt">${esc(baseName(a.folder))}</div><div class="ps muted">${esc(archiveNote(a))}</div>`
    : `<div class="card-top"><div class="poster empty">${ICON_ARCHIVE}</div><div class="ct"><h3>${esc(baseName(a.folder))}</h3><div class="chips"><span class="chip warn">Extract first</span></div><div class="dest mono">${esc(libRel(a.folder))}</div><p class="overview">${esc(archiveNote(a))}: ${esc(a.files.slice(0, 4).join(", "))}${a.files.length > 4 ? "…" : ""}</p><div class="actions"><span style="margin-right:auto"></span>${extractBtn(a)}</div></div></div>`;
  if (state.view === "posters") el.insertAdjacentHTML("beforeend", `<div class="pextract">${extractBtn(a)}</div>`);
  wireExtract(el, a);
  return el;
}

/* ---------- ignore: set files or folders aside until you return them ---------- */
async function ignorePaths(paths) {
  if (!paths.length) return;
  try { await api("POST", "/api/ignore", { paths }); } catch (e) { return toast(e.message); }
  const gone = new Set(paths);
  const isGone = (p) => gone.has(p) || paths.some((d) => p.startsWith(d + "/") || p.startsWith(d + "\\"));
  state.items = state.items.filter((x) => !isGone(x.path));
  state.items.forEach((x, n) => (x.idx = n));
  state.ignored = await api("GET", `/api/ignored?path=${encodeURIComponent(state.cwd)}`).catch(() => state.ignored || []);
  keepFolder(); treeCache.clear(); await buildTree();
  toast(`Ignored ${paths.length === 1 ? baseName(paths[0]) : paths.length + " items"}. Find ${paths.length === 1 ? "it" : "them"} under the Ignored tab to return ${paths.length === 1 ? "it" : "them"}.`);
  showScanResults();
}
async function returnPaths(paths) {
  try { await api("POST", "/api/unignore", { paths }); } catch (e) { return toast(e.message); }
  treeCache.clear(); await buildTree();
  folderResults.delete(state.cwd);
  await scan(state.cwd);
  toast(`Returned ${paths.length === 1 ? baseName(paths[0]) : paths.length + " items"}.`);
}
function renderIgnored() {
  const wall = $("#wall");
  wall.className = "view-list";
  const list = state.ignored || [];
  wall.innerHTML = list.length ? `<div class="ign-head"><span class="small muted">Not scanned or shown until you return ${list.length === 1 ? "it" : "them"}. Nothing was changed on disk.</span>${list.length > 1 ? `<button class="btn ghost" id="ign-all">Return all</button>` : ""}</div>` : `<div class="empty-state">Nothing ignored here.</div>`;
  for (const e of list) {
    const row = document.createElement("div");
    row.className = "hrow ign-row";
    row.innerHTML = `<div><div class="t">${e.folder ? ICON_FOLDER : ICON_FILM} ${esc(e.name)}</div><div class="mono small muted">${esc(libRel(e.path))}</div><div class="small muted">Ignored ${ago(e.time)}${e.exists ? "" : " · no longer on disk"}</div></div><div><button class="btn">Return</button></div>`;
    $("button", row).addEventListener("click", () => returnPaths([e.path]));
    wall.appendChild(row);
  }
  $("#ign-all")?.addEventListener("click", () => returnPaths(list.map((e) => e.path)));
}

function info(g) {
  const m = g.match, first = g.items[0];
  const selectable = g.items.filter((i) => i.match && open_(i));
  const nSel = selectable.filter((i) => i.selected).length;
  const pct = Math.round(g.conf * 100);
  const isTv = m ? m.kind === "tv" : first.guess.kind === "episode";
  const chip = { ready: `<span class="chip good">${pct}% match</span>`, check: `<span class="chip warn">${pct}%, check it</span>`, none: `<span class="chip bad" title="${esc(first.error || "")}">${esc(first.error || "Not found")}</span>`, done: g.inLibrary ? `<span class="chip good" title="Already sorted. Showing the .nfo and pictures in its folder. Use Change to look it up online and overwrite them.">In library</span>` : `<span class="chip good">Sorted</span>` }[g.status];
  const dests = [...new Set(g.items.filter((i) => i.plan?.ok).map((i) => dirUp(i.plan.target, isTv ? 2 : 1)))];
  const subs = g.items.reduce((n, i) => n + i.subtitles.length, 0);
  const seasons = [...new Set(g.items.map((i) => i.overrides.season ?? i.guess.season).filter((s) => s != null))].sort((a, b) => a - b);
  let summary = `${g.items.length} ${isTv ? "episode" : "file"}${g.items.length > 1 ? "s" : ""}`;
  if (isTv && seasons.length) summary = (seasons.length === 1 ? `Season ${seasons[0]}` : `${seasons.length} seasons`) + " · " + summary;
  if (subs) summary += ` · ${subs} subtitle${subs > 1 ? "s" : ""}`;
  const poster = (cls) => m ? `<img class="${cls}" loading="lazy" alt="" src="${esc(posterUrl(m, g.title))}">` : `<div class="${cls} empty">?</div>`;
  return { m, first, selectable, nSel, isTv, chip, dests, summary, poster, seasons };
}

function groupCheckbox(g, i, label) {
  if (!i.selectable.length) return label === undefined ? `<span class="gsel-ph"></span>` : `<span style="margin-right:auto"></span>`;
  const box = `<input type="checkbox" class="gsel" ${i.nSel === i.selectable.length ? "checked" : ""} aria-label="Sort ${esc(g.title)}">`;
  return label === undefined ? box : `<label>${box} ${label}</label>`;
}

function wireGroup(el, g, i) {
  const gsel = $(".gsel", el);
  if (gsel) gsel.indeterminate = i.nSel > 0 && i.nSel < i.selectable.length;
  gsel?.addEventListener("change", (e) => { i.selectable.forEach((x) => (x.selected = e.target.checked)); render(); });
  gsel?.addEventListener("click", (e) => e.stopPropagation());
  $(".change", el)?.addEventListener("click", (e) => { e.stopPropagation(); openMatch(g.items); });
  $(".rescan", el)?.addEventListener("click", (e) => { e.stopPropagation(); rematch(g.items); });
  $(".ignore", el)?.addEventListener("click", (e) => { e.stopPropagation(); ignorePaths(g.items.filter((x) => open_(x)).map((x) => x.path)); });
  $(".info", el)?.addEventListener("click", (e) => { e.stopPropagation(); openDetails(g.items.find((x) => x.plan?.ok) || i.first); });
}

const rescanBtn = (items, what) => items.some((x) => x.cached && open_(x))
  ? `<button class="rescan" title="Remembered from an earlier scan. Click to look ${esc(what)} up again on the sites (forgets your earlier pick for it)." aria-label="Look up again">${ICON_RESCAN}</button>` : "";
async function rematch(items) {
  const paths = items.filter((x) => open_(x)).map((x) => x.path);
  if (!paths.length) return;
  items.forEach((x) => { x.plan = null; x.cached = false; x.rescanning = true; });
  render();
  try {
    const res = await api("POST", "/api/rematch", { paths });
    const fresh = new Map(res.items.map((x) => [x.path, x]));
    for (const x of state.items) {
      const f = fresh.get(x.path);
      if (f) Object.assign(x, f, { cached: false, rescanning: false, selected: !!f.match && f.confidence >= state.threshold && !f.in_library, overrides: {}, plan: null, result: null });
    }
    keepFolder(); render();
    await preview(state.items.filter((x) => fresh.has(x.path) && x.match));
    toast(`Looked up ${paths.length === 1 ? "1 file" : paths.length + " files"} again.`);
  } catch (e) { toast(e.message); items.forEach((x) => (x.rescanning = false)); render(); }
}
const actionBtns = (g, i) => `${i.m ? `<button class="btn ghost info">Details</button>` : ""}${g.done ? "" : `<button class="btn ghost change">${i.m ? "Change" : "Search"}</button><button class="btn ghost ignore" title="Set aside: not scanned or shown again until you return it from the Ignored tab">Ignore</button>`}`;

/* Details view: one wide row per title, overview and every file shown */
function card(g) {
  const i = info(g);
  const el = document.createElement("article");
  el.className = "card" + (i.nSel ? " sel" : "");
  el.innerHTML = `
    <div class="card-top">
      ${i.poster("poster")}
      <div class="ct">
        <h3>${esc(g.title)} ${i.m?.year ? `<span class="y">${i.m.year}</span>` : ""}${rescanBtn(g.items, "this title")}</h3>
        <div class="chips"><span class="chip">${i.isTv ? "TV show" : "Movie"}</span>${i.m ? `<span class="chip">${esc(siteLabel(i.m.provider))}</span>` : ""}${i.chip}</div>
        <div class="chips muted">${esc(i.summary)}${groupBadges(g)}</div>
        ${i.m?.overview ? `<p class="overview">${esc(i.m.overview)}</p>` : ""}
        ${i.dests.length ? `<div class="dest mono">→ ${esc(libRel(i.dests[0]))}${i.dests.length > 1 ? ` (+${i.dests.length - 1})` : ""}</div>` : ""}
        <div class="actions">${groupCheckbox(g, i, `Sort ${i.selectable.length > 1 ? "all " + i.selectable.length : "this"}`)}${actionBtns(g, i)}</div>
      </div>
    </div>`;
  wireGroup(el, g, i);
  const files = document.createElement("div");
  files.className = "files";
  for (const it of g.items) files.appendChild(fileRow(it, g));
  el.appendChild(files);
  return el;
}

/* Posters view: artwork only, click to open the details drawer */
function posterTile(g) {
  const i = info(g);
  const el = document.createElement("article");
  el.className = "ptile" + (i.nSel ? " sel" : "");
  el.innerHTML = `
    <div class="pimg" tabindex="0" role="button" aria-label="${esc(g.title)}: ${i.m ? "show details" : "search"}">${i.poster("pposter")}
      <div class="pcheck">${groupCheckbox(g, i)}</div>
      <div class="pstatus">${i.chip}</div>
    </div>
    <div class="pt">${esc(g.title)}</div>
    <div class="ps muted">${i.m?.year ? i.m.year + " · " : ""}${esc(i.summary)}</div>`;
  wireGroup(el, g, i);
  const open = () => (i.m ? openDetails(g.items.find((x) => x.plan?.ok) || i.first) : openMatch(g.items));
  $(".pimg", el).addEventListener("click", open);
  $(".pimg", el).addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  return el;
}

/* List view: one row per title; TV shows and multi-file movies expand to their episodes/files */
function renderList(wall, shown) {
  const head = document.createElement("div");
  head.className = "lrow lhead";
  const sel = shown.flatMap((g) => g.items.filter((x) => x.match && open_(x)));
  const nSel = sel.filter((x) => x.selected).length;
  head.innerHTML = `<span>${sel.length ? `<input type="checkbox" class="allsel" ${nSel === sel.length ? "checked" : ""} aria-label="Select everything shown">` : ""}</span><span></span><span></span><span>Title</span><span class="lc-site">Site</span><span>Match</span><span class="lc-dest">Goes to</span><span></span>`;
  const all = $(".allsel", head);
  if (all) { all.indeterminate = nSel > 0 && nSel < sel.length; all.addEventListener("change", (e) => { sel.forEach((x) => (x.selected = e.target.checked)); render(); }); }
  wall.appendChild(head);
  for (const g of shown) {
    const i = info(g);
    const many = g.items.length > 1;
    const open = many && openGroups.has(g.key);
    const grp = document.createElement("div");
    grp.className = "lgroup" + (open ? " open" : "") + (i.nSel ? " sel" : "");
    const row = document.createElement("div");
    row.className = "lrow lmain" + (many ? " expandable" : "");
    const single = !many && g.items[0].plan?.ok ? baseName(g.items[0].plan.target) : "";
    const dest = i.dests.length ? libRel(i.isTv || many ? i.dests[0] : g.items[0].plan.target) : "";
    row.innerHTML = `
      <span>${groupCheckbox(g, i)}</span>
      <span>${many ? `<button class="caret-btn" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} ${i.isTv ? "episodes" : "files"}">${ICON_CARET}</button>` : ""}</span>
      ${i.poster("lthumb")}
      <span class="ltitle"><b>${esc(g.title)}</b>${i.m?.year ? ` <span class="y">${i.m.year}</span>` : ""}${rescanBtn(g.items, i.isTv && many ? "this show" : "this title")}<span class="lsub">${groupBadges(g)}${i.isTv ? "TV show" : "Movie"} · ${esc(i.summary)}${!many ? ` · <span title="${esc(g.items[0].name)}">${esc(g.items[0].name)}</span>` : ""}</span></span>
      <span class="lc-site muted small">${i.m ? esc(siteLabel(i.m.provider)) : ""}</span>
      <span>${i.chip}</span>
      <span class="lc-dest mono" title="${esc(dest)}">${esc(dest)}</span>
      <span class="lact">${actionBtns(g, i)}</span>`;
    wireGroup(row, g, i);
    if (many) {
      const toggle = () => { openGroups.has(g.key) ? openGroups.delete(g.key) : openGroups.add(g.key); render(); };
      row.addEventListener("click", (e) => { if (!e.target.closest("button:not(.caret-btn),input,a")) toggle(); });
    }
    grp.appendChild(row);
    if (open) {
      const kids = document.createElement("div");
      kids.className = "lkids";
      let season;
      for (const it of g.items) {
        const s = it.overrides.season ?? it.guess.season;
        if (i.isTv && i.seasons.length > 1 && s !== season) {
          season = s;
          const n = g.items.filter((x) => (x.overrides.season ?? x.guess.season) === s).length;
          kids.insertAdjacentHTML("beforeend", `<div class="lseason">Season ${esc(s ?? "?")} <span class="muted">· ${n} episode${n > 1 ? "s" : ""}</span></div>`);
        }
        kids.appendChild(fileRow(it, g));
      }
      grp.appendChild(kids);
    }
    wall.appendChild(grp);
  }
}

$$(".vbtn").forEach((b) => b.addEventListener("click", () => { state.view = b.dataset.v; localStorage.setItem("mm.view", state.view); render(); }));
$("#expand-all").addEventListener("click", () => {
  const keys = groups().filter((g) => g.items.length > 1).map((g) => g.key);
  const allOpen = keys.length && keys.every((k) => openGroups.has(k));
  keys.forEach((k) => (allOpen ? openGroups.delete(k) : openGroups.add(k)));
  render();
});

function fileRow(it, g) {
  const row = document.createElement("div");
  row.className = "file";
  const done = it.result?.status === "done" || isQueued(it);
  const code = fileLabel(it);
  const newName = it.plan?.ok ? baseName(it.plan.target) : "";
  let body = `<div>${code ? `<span class="code">${esc(code)}</span>` : ""}${esc(newName || it.name)}${g.items.length > 1 ? rescanBtn([it], "this file") : ""}${g.items.length > 1 && !groupBadges(g) ? mediaBadges(it) : ""}</div>`;
  if (newName) body += `<div class="src">from ${esc(it.name)}</div>`;
  if (it.result) { for (const w of it.result.warnings || []) body += `<div class="w">${esc(w)}</div>`; for (const n of it.result.notes || []) body += `<div class="src">${esc(n)}</div>`; }
  else if (it.plan && !it.plan.ok) body += `<div class="e">${esc(it.plan.error)}</div>`;
  else if (it.plan) for (const w of it.plan.warnings) body += `<div class="w">${esc(w)}</div>`;
  const right = it.result ? `<span class="st ${esc(it.result.status)}">${esc({ done: "Sorted", queued: "Waiting", running: "Sorting…", skipped: "Skipped", error: "Failed" }[it.result.status] || it.result.status)}</span>`
    : (g.items.length > 1 && it.match ? `<button class="btn ghost one" title="Fix the match or numbering of just this file">Edit</button>` : "");
  row.innerHTML = `<input type="checkbox" ${it.selected ? "checked" : ""} ${!it.match || done ? "disabled" : ""} aria-label="Sort this file"><div>${body}</div><div>${right}</div>`;
  $("input", row).addEventListener("change", (e) => { it.selected = e.target.checked; render(); });
  $(".one", row)?.addEventListener("click", () => openMatch([it]));
  $(".rescan", row)?.addEventListener("click", (e) => { e.stopPropagation(); rematch([it]); });
  return row;
}

$$(".filter").forEach((b) => b.addEventListener("click", () => { state.filter = b.dataset.f; $$(".filter").forEach((x) => x.classList.toggle("active", x === b)); render(); }));
$("#search-filter").addEventListener("input", render);

// Ticks are remembered too (debounced), so a folder comes back with the same selection.
let lastSavedSel = "", selTimer;
const selSignature = () => state.items.map((x) => (x.selected ? "1" : "0")).join("");
function saveSelection() {
  const sig = selSignature();
  if (!state.items.length || sig === lastSavedSel) return;
  clearTimeout(selTimer);
  selTimer = setTimeout(() => {
    lastSavedSel = sig;
    api("POST", "/api/state", { items: state.items.filter((x) => open_(x)).map((x) => ({ path: x.path, selected: x.selected })) }).catch(() => {});
  }, 800);
}

function updateCount() {
  saveSelection();
  const n = state.items.filter((it) => it.selected).length;
  $("#sel-count").textContent = n ? `${n} file${n > 1 ? "s" : ""} selected` : "Nothing selected";
  $("#sort-btn").disabled = n === 0;
}

$("#sort-btn").addEventListener("click", async () => {
  const items = state.items.filter((it) => it.selected && !isQueued(it));
  const need = [["movie", "#lib-movies", "Movies"], ["tv", "#lib-tv", "TV shows"]]
    .filter(([k, s]) => !$(s).hidden && !$(s).value && items.some((it) => it.match?.kind === k && !it.in_library));
  if (need.length) { toast(`Choose the ${need.map((n) => n[2]).join(" and the ")} library first (next to Sort selected).`); $(need[0][1]).focus(); return; }
  const mode = $("#mode").value;
  if (!(await sortPreview(items, mode))) return;
  const btn = $("#sort-btn");
  btn.disabled = true;
  try {
    // The server sorts in the background (see the Jobs tab): the page stays free while files are copied or moved.
    const titles = [...new Set(items.map((it) => it.match?.title).filter(Boolean))];
    const title = titles.length === 1 ? `${titles[0]}${items.length > 1 ? ` (${items.length} files)` : ""}` : `${items.length} files from ${$("#folder-title").textContent}`;
    const job = await api("POST", "/api/jobs", { jobs: items.map(jobFor), mode, title });
    items.forEach((it) => { it.selected = false; it.result = { status: "queued" }; });
    lastSavedSel = selSignature();
    trackJob(job.id, items);
    render();
    toast(`Sorting ${items.length} file${items.length > 1 ? "s" : ""} in the background. Follow it under Jobs.`);
  } catch (e) { toast(e.message); }
  finally { updateCount(); }
});

/* ---------- background jobs ---------- */
const open_ = (it) => it.result?.status !== "done" && !isQueued(it);  // not sorted and not waiting in a job
const isQueued = (it) => it.result?.status === "queued" || it.result?.status === "running";
const tracked = new Map();  // job id -> the page's items, in the order they were sent
function trackJob(id, items) { tracked.set(id, { items }); pollJobs(); }
let jobsTimer = null;
async function pollJobs() {
  clearTimeout(jobsTimer);
  let data;
  try { data = await api("GET", "/api/jobs"); } catch { jobsTimer = setTimeout(pollJobs, 5000); return; }
  $("#jobs-badge").hidden = !data.active;
  $("#jobs-badge").textContent = data.active || "";
  for (const [id, t] of [...tracked]) {
    const brief = data.jobs.find((j) => j.id === id);
    if (!brief) { tracked.delete(id); continue; }
    if (t.onDone) {
      if (!["queued", "running"].includes(brief.state)) { tracked.delete(id); const job = await api("GET", `/api/jobs/${id}`).catch(() => null); if (job) t.onDone(job); }
      continue;
    }
    const items = t.items;
    const job = await api("GET", `/api/jobs/${id}`).catch(() => null);
    if (!job) continue;
    job.results.forEach((r, i) => { if (items[i]) items[i].result = r || { status: job.state === "running" && i === job.done ? "running" : "queued" }; });
    if (!["queued", "running"].includes(job.state)) {
      tracked.delete(id);
      items.forEach((it, i) => { if (!job.results[i]) it.result = null; });  // cancelled before its turn: back to normal
      folderResults.clear();  // other folders kept on screen may hold what was just sorted: the server knows best
      const c = job.counts;
      const cleaned = job.results.reduce((n, r) => n + (r?.notes || []).length, 0);
      toast(`${job.title}: ${c.done} of ${job.total} sorted${c.skipped ? `, ${c.skipped} skipped` : ""}${c.error ? `, ${c.error} failed` : ""}${cleaned ? `, ${cleaned} emptied download folder${cleaned > 1 ? "s" : ""} removed` : ""}${job.state === "cancelled" ? " (cancelled)" : ""}`);
      refreshTree();
    }
  }
  if ($("#page-sort").classList.contains("active") && state.items.length) render();
  if ($("#page-jobs").classList.contains("active")) drawJobs(data);
  const busy = data.active || tracked.size;
  if (busy || $("#page-jobs").classList.contains("active")) jobsTimer = setTimeout(pollJobs, busy ? 1200 : 5000);
}
const openJobs = new Set();
const JOB_STATE = { queued: "Waiting", running: "Sorting", done: "Finished", cancelled: "Cancelled", interrupted: "Interrupted (app restarted)", failed: "Failed" };
async function drawJobs(data) {
  const list = $("#jobs-list");
  $("#jobs-status").textContent = data.active ? `${data.active} job${data.active > 1 ? "s" : ""} waiting or running` : (data.jobs.length ? "Nothing running" : "");
  $("#jobs-clear").hidden = !data.jobs.some((j) => !["queued", "running"].includes(j.state));
  if (!data.jobs.length) { list.innerHTML = `<div class="empty-state">No jobs yet. Sort selected on the Sort page starts one.</div>`; return; }
  const details = {};
  await Promise.all(data.jobs.filter((j) => openJobs.has(j.id)).map(async (j) => { details[j.id] = await api("GET", `/api/jobs/${j.id}`).catch(() => null); }));
  list.innerHTML = "";
  for (const j of data.jobs) {
    const active = ["queued", "running"].includes(j.state), pct = j.total ? Math.round((j.done / j.total) * 100) : 0, c = j.counts;
    const cls = j.state === "done" ? (c.error || c.skipped ? "warn" : "good") : ["failed", "interrupted"].includes(j.state) ? "bad" : "";
    const row = document.createElement("div");
    row.className = "hrow job" + (j.state === "done" ? " done" : "");
    row.style.gridTemplateColumns = "minmax(0,1fr)";
    const when = j.finished ? `finished ${ago(j.finished)}` : j.started ? `started ${ago(j.started)}` : `added ${ago(j.created)}`;
    row.innerHTML = `<div class="jtop"><span class="t">${esc(j.title)}</span><span class="chip ${cls}">${esc(JOB_STATE[j.state] || j.state)}</span>
        ${active ? `<button class="btn ghost jcancel" ${j.cancel ? "disabled" : ""}>${j.cancel ? "Stopping…" : "Cancel"}</button>` : ""}
        <button class="btn ghost jmore" aria-expanded="${openJobs.has(j.id)}">${openJobs.has(j.id) ? "Hide files" : "Show files"}</button></div>
      <div class="jbar" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%"></i></div>
      <div class="small muted">${j.kind === "extract" ? `${j.state === "done" ? "Unpacked next to the archive" : j.state === "failed" ? "" : "Unpacking"} · ${when}${j.error ? ` · <span class="bad">${esc(j.error)}</span>` : ""}</div>` : `<div class="small muted">${j.done} of ${j.total} · ${c.done} sorted${c.skipped ? ` · ${c.skipped} skipped` : ""}${c.error ? ` · <span class="bad">${c.error} failed</span>` : ""} · ${esc(j.mode)} · ${when}${j.current ? ` · now: ${esc(j.current)}` : ""}${j.error ? ` · <span class="bad">${esc(j.error)}</span>` : ""}</div>`}`;
    const d = details[j.id];
    if (d) {
      const res = document.createElement("div");
      res.className = "jres";
      res.innerHTML = d.results.map((r) => !r ? "" : `<div><span class="st ${esc(r.status)}">${esc((j.kind === "extract" && r.status === "done" ? "Done" : { done: "Sorted", skipped: "Skipped", error: "Failed" }[r.status]) || r.status)}</span><span class="mono" title="${esc(r.target || r.source || "")}">${esc(r.title || baseName(r.source))}${r.target ? ` → ${esc(libRel(r.target))}` : ""}</span>${(r.warnings || []).map((w) => `<span class="w">${esc(w)}</span>`).join("")}${(r.notes || []).map((w) => `<span class="w muted">${esc(w)}</span>`).join("")}</div>`).join("") || `<span class="muted">Nothing sorted yet.</span>`;
      row.appendChild(res);
    }
    $(".jcancel", row)?.addEventListener("click", async () => { await api("POST", `/api/jobs/${j.id}/cancel`).catch((e) => toast(e.message)); pollJobs(); });
    $(".jmore", row).addEventListener("click", () => { openJobs.has(j.id) ? openJobs.delete(j.id) : openJobs.add(j.id); pollJobs(); });
    list.appendChild(row);
  }
}
$("#jobs-clear").addEventListener("click", async () => { await api("DELETE", "/api/jobs").catch((e) => toast(e.message)); pollJobs(); });

/* ---------- dry run: the whole sort as a list before anything moves ---------- */
function previewRow(it, mode) {
  const verb = { move: "Move", hardlink: "Hardlink", copy: "Copy" }[mode];
  const p = it.plan;
  let action, cls = "ok";
  if (!p) { action = "Not checked"; cls = "bad"; }
  else if (!p.ok) { action = "Can't sort"; cls = "bad"; }
  else if (p.conflict || p.duplicate) { action = "Skipped"; cls = "warn"; }
  else if (it.in_library && p.target === it.path) action = "Update metadata";
  else if (it.in_library) action = "Move";
  else action = verb;
  const n = (k) => (p?.ops || []).filter((o) => o.kind === k && !o.exists).length;
  const extra = p?.ok ? [["nfo", ".nfo"], ["image", "picture"], ["subtitle", "subtitle"], ["extra", "extra"]]
    .map(([k, l]) => [n(k), l]).filter(([c]) => c).map(([c, l]) => `${c} ${l}${c > 1 && !l.startsWith(".") ? "s" : ""}`).join(", ") : "";
  const notes = p ? (p.ok ? p.warnings : [p.error]) : ["Not planned yet: close and try again."];
  return { it, action, cls, title: p?.title || it.match?.title || it.name, from: it.path, to: p?.ok ? p.target : "", extra, notes };
}
function sortPreview(items, mode) {
  return new Promise(async (resolve) => {
    const dlg = $("#preview-dialog");
    const missing = items.filter((it) => !it.plan && it.match);
    if (missing.length) await preview(missing);
    const rows = items.map((it) => previewRow(it, mode));
    const counts = rows.reduce((m, r) => ((m[r.action] = (m[r.action] || 0) + 1), m), {});
    const sortable = rows.filter((r) => r.cls === "ok").length;
    $("#pv-summary").textContent = Object.entries(counts).map(([a, c]) => `${a}: ${c}`).join(" · ")
      + (rows.some((r) => r.it.in_library) ? ". What is replaced is kept, so History can undo it." : ". Nothing has moved yet.");
    let filter = "all";
    const draw = () => {
      $("#pv-filters").innerHTML = ["all", ...Object.keys(counts)].map((a) => `<button class="filter ${a === filter ? "active" : ""}" data-a="${esc(a)}">${a === "all" ? "All" : esc(a)}<span class="c">${a === "all" ? rows.length : counts[a]}</span></button>`).join("");
      $$("#pv-filters .filter").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.a; draw(); }));
      $("#pv-list").innerHTML = rows.filter((r) => filter === "all" || r.action === filter).map((r) => `<div class="pv-row">
        <span class="pv-act ${r.cls}">${esc(r.action)}</span>
        <div class="pv-main"><b>${esc(r.title)}</b>
          <div class="mono small muted" title="${esc(r.from)}">${esc(libRel(r.from))}</div>
          ${r.to && r.to !== r.from ? `<div class="mono small" title="${esc(r.to)}">→ ${esc(libRel(r.to))}</div>` : ""}
          ${r.extra ? `<div class="small muted">+ ${esc(r.extra)}</div>` : ""}
          ${r.notes.map((w) => `<div class="small ${r.cls === "bad" ? "bad" : "warnc"}">${esc(w)}</div>`).join("")}
        </div></div>`).join("");
    };
    draw();
    $("#pv-go").textContent = sortable ? `Sort ${sortable} file${sortable > 1 ? "s" : ""}` : "Nothing to sort";
    $("#pv-go").disabled = !sortable;
    const done = (v) => { dlg.close(); resolve(v); };
    $("#pv-go").onclick = () => done(true);
    $("#pv-cancel").onclick = () => done(false);
    dlg.oncancel = (e) => { e.preventDefault(); done(false); };
    $("#pv-report").onclick = () => {
      const q = (s) => `"${String(s ?? "").replace(/"/g, '""')}"`;
      const csv = ["Action,Title,From,To,Also writes,Notes", ...rows.map((r) => [r.action, r.title, r.from, r.to, r.extra, r.notes.join(" | ")].map(q).join(","))].join("\r\n");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" }));
      a.download = `sort-preview-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}.csv`;
      a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
    dlg.showModal();
  });
}

/* ---------- change match ---------- */
let dialogItems = [];
function localMatches(kind) {
  const seen = new Set();
  return dialogItems.map((x) => x.local).filter((l) => l && l.kind === kind && !seen.has(l.id) && seen.add(l.id));
}
function siteOptions(kind, selected) {
  const local = localMatches(kind).length ? `<option value="local" ${selected === "local" ? "selected" : ""}>Local files (already in the folder)</option>` : "";
  return local + state.sites.sites.filter((s) => (kind === "movie" ? s.movies : s.tv) && s.ready && s.search !== false)
    .map((s) => `<option value="${esc(s.id)}" ${s.id === selected ? "selected" : ""}>${esc(s.label)}</option>`).join("");
}
function openMatch(items) {
  dialogItems = items;
  const it = items[0], g = it.guess;
  const kind = it.match?.kind || (g.kind === "movie" ? "movie" : "tv");
  $("#md-file").textContent = items.length > 1 ? `${items.length} files, e.g. ${it.name}` : it.path;
  $("#md-kind").value = kind;
  $("#md-site").innerHTML = siteOptions(kind, it.match?.provider === "local" ? state.sites[kind] : (it.match?.provider || state.sites[kind]));
  $("#md-query").value = it.match?.title || g.title;
  $("#md-year").value = it.match ? "" : (g.year || "");
  $("#md-season").value = it.overrides.season ?? g.season ?? "";
  $("#md-episodes").value = (it.overrides.episodes ?? g.episodes ?? []).join(",");
  toggleEp();
  $("#md-results").innerHTML = "";
  const reuse = it.candidates?.length && it.match && kind === it.match.kind && $("#md-site").value === it.match.provider;
  if (reuse) showResults(it.candidates);
  $("#match-dialog").showModal();
  $("#md-query").focus(); $("#md-query").select();
  if (!reuse) doSearch();
}
function toggleEp() { $("#md-episode-row").hidden = $("#md-kind").value !== "tv" || dialogItems.length > 1; }
$("#md-kind").addEventListener("change", () => { $("#md-site").innerHTML = siteOptions($("#md-kind").value, state.sites[$("#md-kind").value]); toggleEp(); });
$("#md-search").addEventListener("click", doSearch);
$("#md-site").addEventListener("change", doSearch);
$("#md-query").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doSearch(); } });

let searchSeq = 0;
async function doSearch() {
  const ul = $("#md-results"), seq = ++searchSeq;
  if ($("#md-site").value === "local") return showResults(localMatches($("#md-kind").value));
  ul.innerHTML = `<li class="muted"><span class="spinner"></span> Searching ${esc(siteLabel($("#md-site").value))}</li>`;
  try {
    const res = await api("POST", "/api/search", { kind: $("#md-kind").value, query: $("#md-query").value, year: parseInt($("#md-year").value) || null, site: $("#md-site").value || null });
    if (seq === searchSeq) showResults(res);  // an older, slower search must not replace a newer one
  } catch (e) { if (seq === searchSeq) ul.innerHTML = `<li class="muted">${esc(e.message)}</li>`; }
}
function showResults(list) {
  const ul = $("#md-results");
  ul.innerHTML = list.length ? "" : `<li class="muted">Nothing found. Try a shorter title, drop the year, or another site.</li>`;
  for (const m of list) {
    const li = document.createElement("li");
    li.tabIndex = 0;
    li.setAttribute("role", "button");
    li.innerHTML = `<img alt="" loading="lazy" src="${esc(posterUrl(m))}"><div><b>${esc(m.title)}</b> ${m.year ? `<span class="muted">${m.year}</span>` : ""}<div class="ov">${esc(m.overview || "")}</div></div>`;
    li.addEventListener("click", () => choose(m));
    li.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(m); } });
    ul.appendChild(li);
  }
}
/* "5", "1,2", "1 2" or a range "1-3" (a range of up to 50 episodes) */
function parseEpisodes(text) {
  const out = [];
  for (const part of String(text).split(/[,\s]+/).filter(Boolean)) {
    const r = /^(\d+)\s*-\s*(\d+)$/.exec(part);
    if (r && +r[2] >= +r[1] && +r[2] - +r[1] < 50) for (let n = +r[1]; n <= +r[2]; n++) out.push(n);
    else out.push(...part.split("-").map((x) => parseInt(x)).filter((x) => !isNaN(x)));
  }
  return [...new Set(out)];
}
async function choose(m) {
  const items = [...dialogItems];
  // A new title picked for one file also goes to its siblings: files that had the same match before
  // (same show or movie, maybe from another site) and unsure files detected with the same name.
  // Picking the same title again only renumbers that one file.
  const same = (a, b) => a && b && a.provider === b.provider && String(a.id) === String(b.id);
  if (items.length === 1 && !same(items[0].match, m)) {
    const old = items[0].match, t = items[0].guess.title.toLowerCase();
    state.items.forEach((o) => {
      if (items.includes(o) || o.result?.status === "done") return;
      if ((old && same(o.match, old)) || (o.guess.title.toLowerCase() === t && (!o.match || o.confidence < state.threshold))) items.push(o);
    });
  }
  items.forEach((it) => { it.match = m; it.confidence = 1; it.selected = true; it.error = null; it.result = null; it.plan = null; });
  if (dialogItems.length === 1 && m.kind === "tv") {
    const s = parseInt($("#md-season").value);
    const eps = parseEpisodes($("#md-episodes").value);
    dialogItems[0].overrides = { season: isNaN(s) ? undefined : s, episodes: eps.length ? eps : undefined };
  }
  $("#match-dialog").close();
  render();
  api("POST", "/api/state", { items: items.map((x) => ({ path: x.path, match: x.match, confidence: x.confidence, overrides: x.overrides, selected: x.selected })) }).catch(() => {});
  lastSavedSel = selSignature();
  await preview(items);
}

/* ---------- details drawer ---------- */
async function openDetails(it) {
  const body = $("#details-body");
  body.innerHTML = `<div class="dlg"><div><span class="spinner"></span> Loading what was found</div></div>`;
  $("#details").showModal();
  try {
    const job = jobFor(it);
    const [d, artOpts] = await Promise.all([api("POST", "/api/details", job),
      api("GET", `/api/artwork?kind=${encodeURIComponent(job.kind)}&provider=${encodeURIComponent(job.provider)}&id=${encodeURIComponent(job.id)}`).catch((e) => ({ options: {}, chosen: {}, failed: e.message }))]);
    if (!it.media && state.config.read_media_info !== false)
      it.media = (await api("POST", "/api/mediainfo", { paths: [it.path] }).catch(() => ({})))[it.path];
    const m = d.meta;
    const img = (url) => url ? `/api/poster?provider=${encodeURIComponent(d.site)}&url=${encodeURIComponent(url)}&title=${encodeURIComponent(m.title)}` : "";
    const facts = [
      ["Site", `${siteLabel(d.site)} #${m.id}`], ["Year", m.year], ["Released", m.release_date || m.premiered],
      ["Runtime", m.runtime ? m.runtime + " min" : ""], ["Rating", m.rating ? (+m.rating).toFixed(1) + " / 10" : ""],
      ["Genres", (m.genres || []).join(", ")], [d.kind === "movie" ? "Studios" : "Network", d.kind === "movie" ? (m.studios || []).join(", ") : m.network],
      ["Status", m.status], ["Original title", m.original_title && m.original_title !== m.title ? m.original_title : ""],
      ["IMDb", m.imdb_id], ["TMDB", m.tmdb_id], ["TheTVDB", m.tvdb_id], ["TVmaze", m.tvmaze_id],
    ].filter(([, v]) => v);
    const art = [["poster", m.poster_url], ["fanart", m.fanart_url], ...Object.entries(m.extra_art || {}), ...Object.entries(m.season_posters || {}).map(([n, u]) => [`season${n}`, u])].filter(([, u]) => u);
    for (const t of Object.keys(artOpts.options || {})) if (!art.some(([k]) => k === t)) art.push([t, null]);
    const eps = (d.episodes || []).map((e) => `<div class="ep"><b>S${pad(e.season)}E${pad(e.episode)} ${esc(e.title || "No title on this site")}</b>${e.aired ? ` <span class="muted small">aired ${esc(e.aired)}</span>` : ""}${e.overview ? `<div class="muted small">${esc(e.overview)}</div>` : ""}</div>`).join("");
    const ops = d.plan ? d.plan.ops.map((o) => `<li><span class="k">${esc(o.kind)}</span><span class="mono">${esc(libRel(o.dst))}${o.exists ? " (already there, kept)" : ""}</span></li>`).join("") : "";
    const posterSrc = img(m.poster_url) || `/api/poster?provider=fake&title=${encodeURIComponent(m.title)}`;
    body.innerHTML = `
      <div class="hero" style="${m.fanart_url ? `background-image:url('${esc(img(m.fanart_url))}')` : ""}"><button class="close" aria-label="Close">✕</button></div>
      <div class="dhead"><img class="poster" alt="" src="${esc(posterSrc)}"><div><h2>${esc(m.title)}</h2><div class="muted">${d.kind === "movie" ? "Movie" : "TV show"}${m.year ? " · " + m.year : ""}</div></div></div>
      <div class="dbody">
        ${m.tagline ? `<div><i>${esc(m.tagline)}</i></div>` : ""}
        ${m.overview ? `<div>${esc(m.overview)}</div>` : `<div class="muted">This site has no plot summary.</div>`}
        <dl class="facts">${facts.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
        ${eps ? `<div><h4>This file</h4><div class="eps">${eps}</div></div>` : ""}
        ${mediaSection(it)}
        ${d.art_note ? `<div class="note">${esc(d.art_note)}</div>` : ""}
        ${art.length ? `<div><h4>Artwork <span class="muted">· click a picture to choose another</span></h4><div class="arts">${art.map(([k, u]) => {
          const n = (artOpts.options?.[k] || []).length;
          return `<figure data-type="${esc(k)}" class="${n > 1 ? "pickable" : ""}${artOpts.chosen?.[k] ? " chosen" : ""}">${u ? `<img alt="" loading="lazy" src="${esc(img(u))}">` : `<div class="noart">none</div>`}<figcaption>${esc(artLabel(k))}${n ? `<span class="n">${n} option${n > 1 ? "s" : ""}</span>` : ""}${artOpts.chosen?.[k] ? `<span class="n">your pick</span>` : ""}</figcaption></figure>`;
        }).join("")}</div>${artSources(artOpts)}<div id="art-picker"></div></div>` : ""}
        ${ops ? `<div><h4>Files it will write</h4><ul class="oplist">${ops}</ul></div>` : `<div class="muted">${esc(d.plan_error || "")}</div>`}
        ${(d.nfo || []).map((n) => `<details><summary>${esc(baseName(n.path))}</summary><pre>${esc(n.text)}</pre></details>`).join("")}
      </div>`;
  } catch (e) {
    body.innerHTML = `<div class="dlg"><button class="btn close" style="justify-self:end">Close</button><div>${esc(e.message)}</div></div>`;
  }
  $(".close", body)?.addEventListener("click", () => $("#details").close());
  wireArtPicker(it, body);
}

function artSources(res) {
  const src = res.sources || [];
  if (res.failed) return `<div class="art-sources"><span class="chip bad">Couldn't look for other images: ${esc(res.failed)}${/not found|404/i.test(res.failed) ? " (restart the app so it loads the update)" : ""}</span><button class="btn ghost art-refresh">Search again</button></div>`;
  if (!src.length) return "";
  return `<div class="art-sources"><span class="muted small">Looked on:</span>${src.map((s) => s.count
    ? `<span class="chip good" title="${esc(s.label)}">${esc(s.label)} · ${s.count}</span>`
    : `<span class="chip ${s.error ? "bad" : ""}" title="${esc(s.note)}">${esc(s.label)}: ${esc(s.note)}</span>`).join("")}
    <button class="btn ghost art-refresh" title="Ask every site again">Search again</button></div>`;
}

function artLabel(t) {
  const m = /^season(\d+)$/.exec(t);
  if (m) return +m[1] === 0 ? "Specials poster" : `Season ${m[1]} poster`;
  return { poster: "Poster", fanart: "Fanart", clearlogo: "Clear logo", clearart: "Clear art", banner: "Banner", landscape: "Landscape" }[t] || t;
}

function wireArtPicker(it, body) {
  if (!it.match) return;
  const job = jobFor(it);
  const q = `kind=${encodeURIComponent(job.kind)}&provider=${encodeURIComponent(job.provider)}&id=${encodeURIComponent(job.id)}`;
  const img = (url) => `/api/poster?provider=${encodeURIComponent(job.provider)}&url=${encodeURIComponent(url)}&title=${encodeURIComponent(it.match.title)}`;
  $(".art-refresh", body)?.addEventListener("click", async (e) => {
    e.target.disabled = true; e.target.innerHTML = `<span class="spinner"></span> Searching`;
    await api("GET", "/api/artwork?refresh=true&" + q).catch((err) => toast(err.message));
    openDetails(it);
  });
  $$(".arts figure.pickable", body).forEach((fig) => fig.addEventListener("click", async () => {
    const type = fig.dataset.type, box = $("#art-picker", body);
    $$(".arts figure", body).forEach((f) => f.classList.toggle("open", f === fig));
    box.innerHTML = `<div class="muted small"><span class="spinner"></span> Loading choices</div>`;
    const res = await api("GET", "/api/artwork?" + q);
    const list = res.options[type] || [];
    const current = res.chosen[type] || list[0]?.url;
    const bySource = {};
    list.forEach((o) => { bySource[o.source] = (bySource[o.source] || 0) + 1; });
    box.innerHTML = `<div class="pick-head"><b>${esc(artLabel(type))}</b> <span class="muted small">${list.length} found</span>
        ${res.chosen[type] ? `<button class="btn ghost reset">Back to automatic</button>` : ""}<button class="btn ghost done">Close</button></div>
      ${Object.keys(bySource).length > 1 ? `<div class="pick-src"><button class="psrc on" data-s="">All</button>${Object.entries(bySource).map(([s, n]) => `<button class="psrc" data-s="${esc(s)}">${esc(s)} · ${n}</button>`).join("")}</div>` : ""}
      <div class="pick-grid ${type === "poster" || type.startsWith("season") ? "tall" : ""}">${list.map((o, i) => `
        <button class="pick ${o.url === current ? "on" : ""}" data-i="${i}" data-s="${esc(o.source)}" title="${esc(o.source)}${o.lang ? " · " + esc(o.lang) : ""}">
          <img alt="" loading="lazy" src="${esc(img(o.thumb || o.url))}">
          <span>${esc(o.source)}${o.lang ? " · " + esc(o.lang) : ""}${o.likes ? ` · ♥ ${o.likes}` : ""}${o.auto ? " · <b>automatic pick</b>" : ""}</span>
        </button>`).join("")}</div>`;
    $$(".psrc", box).forEach((b) => b.addEventListener("click", () => {
      $$(".psrc", box).forEach((x) => x.classList.toggle("on", x === b));
      $$(".pick", box).forEach((p) => { p.hidden = !!b.dataset.s && p.dataset.s !== b.dataset.s; });
    }));
    const save = async (url) => {
      try {
        await api("PUT", "/api/artwork", { ...job, type, url });
        toast(url ? `${artLabel(type)} changed` : `${artLabel(type)} back to automatic`);
        const same = state.items.filter((x) => x.match && x.match.provider === job.provider && String(x.match.id) === String(job.id));
        if (type === "poster") {
          const pick = url ? (list.find((o) => o.url === url)?.thumb || url) : (list.find((o) => o.auto)?.url || null);
          if (pick) same.forEach((x) => { x.match = { ...x.match, poster_url: pick }; });
        }
        same.forEach((x) => (x.plan = null));
        render();
        openDetails(it);
        preview(same.filter((x) => open_(x)));
      } catch (e) { toast(e.message); }
    };
    $$(".pick", box).forEach((b) => b.addEventListener("click", () => save(list[+b.dataset.i].url)));
    $(".reset", box)?.addEventListener("click", () => save(null));
    $(".done", box).addEventListener("click", () => { box.innerHTML = ""; fig.classList.remove("open"); });
    box.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }));
}
$("#details").addEventListener("click", (e) => { if (e.target.id === "details") $("#details").close(); });

/* ---------- history ---------- */
function ago(t) {
  const s = Math.round(Date.now() / 1000 - t);
  return s < 90 ? "just now" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : new Date(t * 1000).toLocaleString();
}
async function loadAuto() {
  const a = await api("GET", "/api/auto").catch(() => null);
  const box = $("#auto-box");
  box.hidden = !a || (!a.enabled && !a.log.length);
  if (box.hidden) return;
  const what = [a.watching.length && `watching ${a.watching.join(", ")}`, a.torrent_client && `torrents tagged in ${a.torrent_client === "qbittorrent" ? "qBittorrent" : "Transmission"}`].filter(Boolean).join(" and ");
  $("#auto-status").textContent = a.enabled ? `On: ${what}, every ${a.every_minutes} min. Last run ${a.last_run ? ago(a.last_run) : "not yet"}.` : "Off. Turn it on in Settings.";
  $("#auto-run").hidden = !a.enabled;
  $("#auto-waiting").innerHTML = a.waiting.length
    ? `<h3 class="sub">Waiting for you (${a.waiting.length})</h3>` + a.waiting.map((w) => `<div class="hrow"><div><div class="t">${esc(w.name)}</div><div class="small muted">${esc(w.why)}${w.match ? ` · best guess: ${esc(w.match)}` : ""} · ${esc(w.source)}</div></div><div><button class="btn" data-dir="${esc(dirUp(w.path, 1))}">Open</button></div></div>`).join("")
    : `<p class="small muted">Nothing waiting for you.</p>`;
  $$("#auto-waiting button[data-dir]").forEach((b) => b.addEventListener("click", async () => { showPage("sort"); await revealFolder(b.dataset.dir); }));
  $("#auto-log").innerHTML = a.log.length ? a.log.map((e) => `<div class="small" style="margin:6px 0"><b>${esc(e.source)}</b> · ${ago(e.time)} · ${(e.sorted || []).length} sorted, ${(e.waiting || []).length} waiting${e.tagged ? ` · tagged ${esc(e.tagged)}` : ""}${(e.errors || []).map((x) => `<div class="bad">${esc(x)}</div>`).join("")}${e.error && !(e.errors || []).length ? `<div class="bad">${esc(e.error)}</div>` : ""}</div>`).join("") : `<p class="small muted">No runs yet.</p>`;
}
$("#auto-run").addEventListener("click", async () => {
  const b = $("#auto-run"); b.disabled = true; b.innerHTML = `<span class="spinner"></span> Running`;
  try { const r = await api("POST", "/api/auto/run"); const n = r.runs.reduce((s, x) => s + (x.sorted || []).length, 0); toast(`${n} sorted`); }
  catch (e) { toast(e.message); }
  b.disabled = false; b.textContent = "Run now";
  loadHistory();
});

async function loadHistory() {
  loadAuto();
  const rows = await api("GET", "/api/history");
  const box = $("#history");
  box.innerHTML = rows.length ? "" : `<div class="empty-state">Nothing sorted yet.</div>`;
  for (const e of rows) {
    const r = document.createElement("div");
    r.className = "hrow";
    r.innerHTML = `<div><div class="t">${esc(e.title)}</div><div class="mono muted">${esc(libRel(e.target))}</div><div class="small muted">${new Date(e.time * 1000).toLocaleString()} · ${esc(e.mode)} · from ${esc(baseName(e.source))}</div></div>
      <div>${e.undone ? `<span class="muted small">Undone</span>` : `<button class="btn">Undo</button>`}</div>`;
    $("button", r)?.addEventListener("click", async () => {
      if (!confirm(`Put "${e.title}" back where it came from?`)) return;
      try { const res = await api("POST", `/api/undo/${e.id}`); toast(res.problems.length ? res.problems.join(" ") : "Undone"); } catch (err) { toast(err.message); }
      loadHistory();
    });
    box.appendChild(r);
  }
}

/* ---------- library health ---------- */
const health = { report: null, filter: "all", picked: new Set(), paths: new Set(), treeBuilt: false };
async function healthTree() {
  if (health.treeBuilt) return;
  health.treeBuilt = true;
  const roots = (await listing(null)).dirs.filter((d) => (d.kind === "movies" || d.kind === "tv") && !d.missing);
  const ul = $("#health-tree"); ul.innerHTML = "";
  for (const d of roots) ul.appendChild(healthNode(d));
}
function healthNode(d) {
  const li = document.createElement("li");
  const row = document.createElement("div");
  row.className = "hnode";
  row.innerHTML = `<button type="button" class="caret ${d.has_dirs === false ? "none" : ""}" aria-label="Show folders inside">${ICON_CARET}</button>
    <label><input type="checkbox" value="${esc(d.path)}"> ${d.kind ? ICON_KIND[d.kind] : ICON_FOLDER} ${esc(d.name)}</label><span class="tcount">${d.videos ?? ""}</span>`;
  li.appendChild(row);
  const box = $("input", row);
  box.checked = health.paths.has(d.path);
  box.addEventListener("change", () => { if (box.checked) health.paths.add(d.path); else health.paths.delete(d.path); healthScope(); });
  $(".caret", row).addEventListener("click", async () => {
    const open = li.querySelector(":scope > ul");
    if (open) { li.removeChild(open); $(".caret", row).classList.toggle("open", false); return; }
    $(".caret", row).classList.toggle("open", true);
    const data = await listing(d.path);
    const ul = document.createElement("ul");
    for (const c of data.dirs) if (c.videos) ul.appendChild(healthNode(c));
    if (!ul.children.length) ul.innerHTML = `<li class="small muted" style="padding-left:28px">No folders with videos inside.</li>`;
    li.appendChild(ul);
    healthScope();
  });
  return li;
}
function healthScope() {
  // A ticked folder covers everything inside it.
  $$("#health-tree input").forEach((b) => {
    const covered = [...health.paths].some((p) => b.value !== p && (b.value.startsWith(p + "/") || b.value.startsWith(p + "\\")));
    b.disabled = covered; b.checked = covered || health.paths.has(b.value);
  });
  const n = health.paths.size;
  $("#health-scope").textContent = n ? [...health.paths].map((p) => libRel(p)).join(", ") : "all your libraries";
  $("#health-check").textContent = n ? `Check ${n} folder${n > 1 ? "s" : ""}` : "Check libraries";
}
const FIX_LABEL = { rename: "Rename", remove: "Remove" };
async function loadHealth() {
  if (!state.config) state.config = await api("GET", "/api/config");
  healthTree();
  if (!health.report) health.report = await api("GET", "/api/health").catch(() => null);
  drawHealth();
}
function drawHealth() {
  const r = health.report;
  const list = $("#health-list");
  if (!r || !r.issues) {
    $("#health-status").textContent = "Not checked yet.";
    $("#health-filters").innerHTML = ""; list.innerHTML = ""; $("#health-bar").hidden = true;
    return;
  }
  $("#health-status").textContent = `${r.videos} video${r.videos === 1 ? "" : "s"} in ${r.libraries.join(", ")}, checked ${ago(r.time)}${r.online ? " against the sites" : ""}${r.paths?.length ? ` (only ${r.paths.map((p) => libRel(p)).join(", ")})` : ""}.`;
  $("#health-online").checked = !!r.online;
  const counts = {};
  for (const i of r.issues) counts[i.label] = (counts[i.label] || 0) + 1;
  $("#health-filters").innerHTML = r.issues.length ? ["all", ...Object.keys(counts)].map((k) => `<button class="filter ${k === health.filter ? "active" : ""}" data-k="${esc(k)}">${k === "all" ? "All" : esc(k)}<span class="c">${k === "all" ? r.issues.length : counts[k]}</span></button>`).join("") : "";
  $$("#health-filters .filter").forEach((b) => b.addEventListener("click", () => { health.filter = b.dataset.k; drawHealth(); }));
  const shown = r.issues.filter((i) => health.filter === "all" || i.label === health.filter);
  list.innerHTML = (r.notes || []).map((n) => `<div class="note">${esc(n)}</div>`).join("") + (r.issues.length ? "" : `<div class="empty-state"><h2>All good</h2><p>No problems found.</p></div>`);
  for (const i of shown) {
    const row = document.createElement("div");
    row.className = "hrow health-row";
    const fixable = i.fix === "rename" || i.fix === "remove";
    const files = i.paths ? i.paths.map((p) => `<div class="mono small muted">${esc(libRel(p))}</div>`).join("") : "";
    row.innerHTML = `${fixable ? `<input type="checkbox" ${health.picked.has(i.id) ? "checked" : ""} aria-label="Pick for repair">` : "<span></span>"}
      <div><div class="t"><span class="chip">${esc(i.label)}</span> ${esc(i.title || i.name)}</div>
        <div class="mono small muted" title="${esc(i.path)}">${esc(libRel(i.path))}</div>${files}
        <div class="small">${esc(i.detail || "")}</div></div>
      <div>${fixable ? `<span class="small muted">${FIX_LABEL[i.fix]}</span>` : i.fix === "open" ? `<button class="btn">Open</button>` : canFind(i) ? `<button class="btn find-feed">Find</button>` : ""}</div>`;
    $("input", row)?.addEventListener("change", (e) => { e.target.checked ? health.picked.add(i.id) : health.picked.delete(i.id); healthBar(); });
    $(".find-feed", row)?.addEventListener("click", () => findEpisodes(i));
    $("button:not(.find-feed)", row)?.addEventListener("click", async () => {
      const dir = /\.[a-z0-9]{2,4}$/i.test(i.path) ? dirUp(i.path, 1) : i.path;
      showPage("sort"); await revealFolder(dir);
    });
    list.appendChild(row);
  }
  healthBar();
}
const canFind = (i) => i.type === "missing_episodes" && i.show && (state.config?.feeds || []).length && state.config?.torrent_client;
async function findEpisodes(i) {
  const dlg = $("#feed-dialog"), list = $("#feed-results"), status = $("#feed-status");
  const what = i.episodes?.length ? `season ${i.season}, ${i.episodes.map((e) => "E" + String(e).padStart(2, "0")).join(" ")}` : `season ${i.season}`;
  $("#feed-title").textContent = `${i.show}: ${what}`;
  list.innerHTML = ""; status.className = "muted small"; status.innerHTML = `<span class="spinner"></span> Asking your feeds`;
  if (!dlg.open) dlg.showModal();
  let r;
  try { r = await api("POST", "/api/feeds/search", { show: i.show, season: i.season, episodes: i.episodes }); }
  catch (e) { status.textContent = e.message; status.className = "small bad"; return; }
  status.textContent = (r.results.length ? `${r.results.length} release${r.results.length === 1 ? "" : "s"}, most seeded first. Pick one to send it to your torrent client.` : "Nothing found in your feeds.") + (r.notes.length ? " " + r.notes.join(" ") : "");
  for (const x of r.results) {
    const li = document.createElement("li");
    li.innerHTML = `<div><div>${esc(x.title)}</div><div class="meta">${esc(x.feed)} · ${x.size ? fmtSize(x.size) : "size unknown"}${x.seeders != null ? ` · ${x.seeders} seeders` : ""}</div></div><button class="btn primary">Get</button>`;
    $("button", li).addEventListener("click", async (ev) => {
      const b = ev.target; b.disabled = true;
      try { toast((await api("POST", "/api/feeds/grab", { id: x.id })).message); b.textContent = "Sent"; }
      catch (e) { toast(e.message); b.disabled = false; }
    });
    list.appendChild(li);
  }
}
$("#feed-close").addEventListener("click", () => $("#feed-dialog").close());
function healthBar() {
  const fixable = (health.report?.issues || []).filter((i) => i.fix === "rename" || i.fix === "remove");
  for (const id of [...health.picked]) if (!fixable.some((i) => i.id === id)) health.picked.delete(id);
  $("#health-bar").hidden = !fixable.length;
  $("#health-sel").textContent = `${health.picked.size} of ${fixable.length} repairable picked`;
  $("#health-repair").disabled = !health.picked.size;
}
$("#health-check").addEventListener("click", async () => {
  const b = $("#health-check"); b.disabled = true; b.innerHTML = `<span class="spinner"></span> Checking`;
  try { health.report = await api("POST", "/api/health/check", { naming: $("#health-naming").checked, online: $("#health-online").checked, paths: [...health.paths] }); health.picked.clear(); drawHealth(); }
  catch (e) { toast(e.message); }
  b.disabled = false; healthScope();
});
$("#health-all").addEventListener("click", () => {
  (health.report?.issues || []).filter((i) => (i.fix === "rename" || i.fix === "remove") && (health.filter === "all" || i.label === health.filter)).forEach((i) => health.picked.add(i.id));
  drawHealth();
});
$("#health-repair").addEventListener("click", async () => {
  const picked = health.report.issues.filter((i) => health.picked.has(i.id));
  const ren = picked.filter((i) => i.fix === "rename").length, rem = picked.filter((i) => i.fix === "remove").length;
  if (!confirm([ren && `Rename ${ren} video${ren > 1 ? "s" : ""} (with ${ren > 1 ? "their" : "its"} .nfo, pictures and subtitles) to your naming.`, rem && `Remove ${rem} leftover${rem > 1 ? "s" : ""} (kept in the config folder, so History can undo it).`].filter(Boolean).join("\n") + "\n\nGo ahead?")) return;
  const b = $("#health-repair"); b.disabled = true; b.innerHTML = `<span class="spinner"></span> Repairing`;
  try {
    const out = await api("POST", "/api/health/repair", { ids: [...health.picked], paths: health.report.paths || [], naming: $("#health-naming").checked });
    health.report = out.report; health.picked.clear(); drawHealth();
    toast(`${out.done.length} repaired` + (out.problems.length ? `. ${out.problems.join(" ")}` : ""));
    treeCache.clear(); folderResults.clear();
  } catch (e) { toast(e.message); }
  b.textContent = "Repair selected"; healthBar();
});

/* ---------- settings ---------- */
const KEY_FIELDS = { tmdb: "tmdb_api_key", tvdb: "tvdb_api_key", trakt: "trakt_client_id", omdb: "omdb_api_key" };
async function loadSettings() {
  const [c, sites] = await Promise.all([api("GET", "/api/config"), api("GET", "/api/sites")]);
  state.config = c; state.sites = sites;
  const opt = (kind, cur) => `<option value="auto">Automatic</option>` + sites.sites.filter((s) => s[kind] && s.search !== false).map((s) => `<option value="${s.id}" ${s.id === cur ? "selected" : ""}>${esc(s.label)}${s.ready ? "" : " (needs key)"}</option>`).join("");
  $("#f-movie-site").innerHTML = opt("movies", c.movie_provider);
  $("#f-tv-site").innerHTML = opt("tv", c.tv_provider);
  $("#site-keys").innerHTML = sites.sites.filter((s) => s.id !== "fake" && s.id !== "local").map((s) => {
    const cover = [s.movies && "movies", s.tv && "TV"].filter(Boolean).join(" and ");
    const field = KEY_FIELDS[s.id];
    const input = field ? `<input type="password" name="${field}" id="f-${field}" placeholder="${c[field] ? "saved, leave empty to keep" : "not set"}">` : `<span class="muted small">No key needed</span>`;
    const pin = s.id === "tvdb" ? `<input type="password" name="tvdb_pin" id="f-tvdb_pin" placeholder="${c.tvdb_pin ? "PIN saved" : "Subscriber PIN, if your key needs one"}" style="margin-top:6px">` : "";
    return `<div class="site"><div><div class="nm">${esc(s.label)}</div><div class="cov">${cover}</div>${s.key_url && field ? `<a href="${esc(s.key_url)}" target="_blank" rel="noopener">Get a key</a>` : ""}</div><div style="display:grid">${input}${pin}</div></div>`;
  }).join("");
  $("#f-fanart").placeholder = c.fanart_api_key ? "saved, leave empty to keep" : "not set";
  fillFolderList(c.folders || []);
  $("#feed-list").innerHTML = ""; (c.feeds || []).forEach((f) => $("#feed-list").appendChild(feedRow(f)));
  for (const el of $$("#auto-panel [name]")) if (el.type !== "password" && !["auto_movies_to", "auto_tv_to"].includes(el.name)) el.value = c[el.name] ?? "";
  $("#f-tpass").value = ""; $("#f-tpass").placeholder = c.torrent_password ? "saved, leave empty to keep" : "";
  for (const [kind, sel, key] of [["movies", "#f-auto-movies", "auto_movies_to"], ["tv", "#f-auto-tv", "auto_tv_to"]]) {
    const libs = (c.folders || []).filter((f) => f.kind === kind);
    $(sel).innerHTML = (libs.length > 1 ? `<option value="">Choose (needed: you have ${libs.length})</option>` : `<option value="">${libs.length ? esc(libs[0].name) : "No library yet"}</option>`)
      + (libs.length > 1 ? libs.map((f) => `<option value="${esc(f.name)}">${esc(f.name)}</option>`).join("") : "");
    $(sel).value = libs.some((f) => f.name === c[key]) ? c[key] : "";
  }
  fillLibraries();
  langs = String(c.language || "en-US").split(",").map((x) => x.trim()).filter(Boolean); drawLangs(); $("#f-nfo").checked = c.write_nfo; $("#f-img").checked = c.download_images; $("#f-mi").checked = c.read_media_info !== false; $("#f-cleanup").checked = c.cleanup_sources !== false;
  $("#f-mode").value = c.mode; $("#f-min").value = c.min_video_mb; $("#f-cache-days").value = c.cache_days ?? 30; $("#f-mt").value = c.movie_template; $("#f-et").value = c.episode_template;
  loadPresets().then(() => fillPresetSelect(c.naming_preset || ""));
  cacheStats();
  showHeader(c, sites);
}
function folderRow(f = { name: "", path: "", kind: "unsorted" }) {
  const row = document.createElement("div");
  row.className = "folder-row";
  row.innerHTML = `<input class="fr-name" placeholder="Name, e.g. Kids movies" value="${esc(f.name)}" aria-label="Name">
    <select class="fr-kind" aria-label="Type">${Object.entries(KIND_LABEL).map(([k, l]) => `<option value="${k}" ${k === f.kind ? "selected" : ""}>${l}</option>`).join("")}</select>
    <input class="fr-path mono" placeholder="/media/..." value="${esc(f.path)}" aria-label="Path" spellcheck="false">
    <label class="check fr-watch" title="Sort new downloads here on their own (see Automatic sorting)"><input type="checkbox" ${f.watch ? "checked" : ""}> Watch</label>
    <button type="button" class="btn ghost fr-del" title="Remove from the list (the folder itself is not touched)" aria-label="Remove">✕</button>`;
  $(".fr-del", row).addEventListener("click", () => row.remove());
  const kindChanged = () => { $(".fr-watch", row).style.visibility = $(".fr-kind", row).value === "unsorted" ? "visible" : "hidden"; };
  $(".fr-kind", row).addEventListener("change", kindChanged); kindChanged();
  return row;
}
function fillFolderList(list) {
  const box = $("#folder-list");
  box.innerHTML = `<div class="folder-head muted small"><span>Name</span><span>Type</span><span>Path</span><span></span><span></span></div>`;
  list.forEach((f) => box.appendChild(folderRow(f)));
}
$("#add-folder").addEventListener("click", () => { const r = folderRow(); $("#folder-list").appendChild(r); $(".fr-name", r).focus(); });
const folderValues = () => $$("#folder-list .folder-row").map((r) => ({ name: $(".fr-name", r).value.trim(), kind: $(".fr-kind", r).value, path: $(".fr-path", r).value.trim(), watch: $(".fr-watch input", r).checked }))
  .filter((f) => f.path);

function feedRow(f = { name: "", kind: "torznab", url: "", apikey: "" }) {
  const row = document.createElement("div");
  row.className = "feed-row";
  row.innerHTML = `<input class="fd-name" placeholder="Name" value="${esc(f.name)}" aria-label="Name">
    <select class="fd-kind" aria-label="Type"><option value="torznab" ${f.kind !== "rss" ? "selected" : ""}>Torznab</option><option value="rss" ${f.kind === "rss" ? "selected" : ""}>RSS</option></select>
    <input class="fd-url mono" placeholder="http://prowlarr:9696/1/api" value="${esc(f.url)}" aria-label="Feed address" spellcheck="false">
    <input class="fd-key" type="password" autocomplete="new-password" placeholder="API key" value="${f.apikey ? "set" : ""}" aria-label="API key">
    <button type="button" class="btn fd-test">Test</button>
    <button type="button" class="btn ghost fd-del" aria-label="Remove" title="Remove from the list">✕</button>`;
  $(".fd-del", row).addEventListener("click", () => { row.remove(); settingsDirty(true); });
  $(".fd-test", row).addEventListener("click", async () => {
    const msg = $("#feed-msg"); msg.innerHTML = `<span class="spinner"></span> Saving and asking the feed`; msg.className = "small muted";
    if (!(await saveSettings())) { msg.textContent = "Fix the settings first."; msg.className = "small bad"; return; }
    let name = $(".fd-name", row).value.trim();
    if (!name) { try { name = new URL($(".fd-url", row).value).hostname; } catch { name = ""; } }
    try { msg.textContent = (await api("POST", "/api/feeds/test", { name })).message; msg.className = "small ok"; }
    catch (e) { msg.textContent = e.message; msg.className = "small bad"; }
  });
  return row;
}
$("#add-feed").addEventListener("click", () => { const r = feedRow(); $("#feed-list").appendChild(r); $(".fd-name", r).focus(); settingsDirty(true); });
const feedValues = () => $$("#feed-list .feed-row").map((r) => ({ name: $(".fd-name", r).value.trim(), kind: $(".fd-kind", r).value, url: $(".fd-url", r).value.trim(), apikey: $(".fd-key", r).value })).filter((f) => f.url);

async function saveSettings() {
  const form = $("#settings-form"), msg = $("#settings-msg");
  const body = { folders: folderValues(), feeds: feedValues() };
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") body[el.name] = el.checked;
    else if (el.type === "number") { if (el.value.trim() !== "") body[el.name] = parseInt(el.value); }  // blank keeps the saved value
    else if (el.type === "password") { if (el.name && el.value) body[el.name] = el.value; }
    else body[el.name] = el.value;
  }
  const foldersBefore = JSON.stringify((state.config.folders || []).map((f) => [f.name, f.path, f.kind]));
  msg.className = "muted"; msg.innerHTML = `<span class="spinner"></span> Saving`;
  try {
    await api("PUT", "/api/config", body);
    msg.textContent = "Saved."; msg.className = "small ok"; settingsDirty(false);
    await loadSettings();
    // Only a change of folders sends the tree back to the first folder; otherwise you stay where you were.
    if (JSON.stringify((state.config.folders || []).map((f) => [f.name, f.path, f.kind])) !== foldersBefore) { state.cwd = null; folderResults.clear(); }
    refreshTree();
    return true;
  } catch (err) { msg.textContent = err.message; msg.className = "small bad"; return false; }
}
$("#settings-form").addEventListener("submit", (e) => { e.preventDefault(); saveSettings(); });
function settingsDirty(on) { $("#settings-form").classList.toggle("dirty", on); if (on) { $("#settings-msg").textContent = "Unsaved changes"; $("#settings-msg").className = "small warnc"; } }
$("#settings-form").addEventListener("input", (e) => { if (!e.target.closest("#check-result")) settingsDirty(true); });
$("#settings-form").addEventListener("click", (e) => { if (e.target.closest(".fr-del,#add-folder,#lang-list button")) settingsDirty(true); });
async function cacheStats() {
  const s = await api("GET", "/api/cache").catch(() => null);
  if (s) $("#cache-stats").textContent = `${s.files} file${s.files === 1 ? "" : "s"} and ${s.folders} folder${s.folders === 1 ? "" : "s"} remembered (${Math.max(1, Math.round(s.bytes / 1024))} KB). ${$("#f-cache-days").value === "0" ? "Kept until sorted or forgotten." : `Anything unused for ${$("#f-cache-days").value || 30} days is forgotten.`}`;
}
$("#clear-cache").addEventListener("click", async () => {
  if (!confirm("Forget every remembered match, pick and video detail? Your media folders are not touched.")) return;
  await api("DELETE", "/api/cache");
  folderResults.clear(); treeCache.clear();
  toast("Forgotten. Folders will be looked up again when you scan them.");
  cacheStats();
});

$("#torrent-test").addEventListener("click", async () => {
  const msg = $("#torrent-msg");
  msg.innerHTML = `<span class="spinner"></span> Saving and connecting`;
  if (!(await saveSettings())) { msg.textContent = "Fix the settings first: " + $("#settings-msg").textContent; msg.className = "small bad"; return; }
  msg.innerHTML = `<span class="spinner"></span> Connecting`;
  try { msg.textContent = (await api("POST", "/api/torrent/test")).message; msg.className = "small ok"; }
  catch (e) { msg.textContent = e.message; msg.className = "small bad"; }
});

$("#check-keys").addEventListener("click", async () => {
  const box = $("#check-result");
  if ($("#settings-form").classList.contains("dirty") && !(await saveSettings())) return;
  box.innerHTML = `<span class="spinner"></span> Asking each site`;
  try {
    const r = await api("POST", "/api/check-keys");
    const label = (k) => k === "fanart" ? "Fanart.tv" : siteLabel(k);
    box.innerHTML = Object.entries(r).map(([k, v]) => `<div><b class="${v.ok ? "ok" : "bad"}">${v.ok ? "✓" : "✕"}</b> ${esc(label(k))}: ${esc(v.message)}</div>`).join("");
  } catch (e) { box.textContent = e.message; }
});
$("#password-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("POST", "/api/password", { current: $("#pw-current").value, new: $("#pw-new").value });
    $("#pw-msg").textContent = "Password changed. Other devices are signed out.";
    $("#pw-current").value = $("#pw-new").value = "";
  } catch (err) { $("#pw-msg").textContent = err.message; }
});

function showHeader(c, sites) {
  const mv = sites.movie ? siteLabel(sites.movie) : "none yet (add a key)";
  const tv = sites.tv ? siteLabel(sites.tv) : "none yet";
  $("#site-pill").textContent = `Movies: ${mv} · TV: ${tv}${sites.fanart ? " · Fanart.tv" : ""}`;
  $("#mode").value = c.mode;
  if (c.user && !c.auth_disabled) { $("#who").hidden = false; $("#who-name").textContent = c.user; }
  $("#account-note").textContent = c.auth_disabled ? "Sign-in is turned off (MM_AUTH_DISABLED)." : `Signed in as ${c.user}.`;
  $$("#password-form .two, #password-form .row").forEach((el) => (el.hidden = !!c.auth_disabled));
}

/* ---------- appearance (kept in this browser) and keyboard ---------- */
const themeSel = $("#theme");
themeSel.value = localStorage.getItem("mm.theme") || "";
themeSel.addEventListener("change", () => {
  if (themeSel.value) { localStorage.setItem("mm.theme", themeSel.value); document.documentElement.dataset.theme = themeSel.value; }
  else { localStorage.removeItem("mm.theme"); delete document.documentElement.dataset.theme; }
});
const sizeSel = $("#ui-size");
sizeSel.value = localStorage.getItem("mm.size") || "";
sizeSel.addEventListener("change", () => {
  if (sizeSel.value) { localStorage.setItem("mm.size", sizeSel.value); document.documentElement.dataset.size = sizeSel.value; }
  else { localStorage.removeItem("mm.size"); delete document.documentElement.dataset.size; }
});
document.addEventListener("keydown", (e) => {
  // "/" jumps to Filter titles on the Sort page, as in most web apps; Esc there clears it.
  const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName) || document.querySelector("dialog[open]");
  if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && $("#page-sort").classList.contains("active") && !$("#toolbar2").hidden) { e.preventDefault(); $("#search-filter").focus(); }
  else if (e.key === "Escape" && document.activeElement === $("#search-filter") && $("#search-filter").value) { $("#search-filter").value = ""; render(); }
});

Promise.all([api("GET", "/api/config"), api("GET", "/api/sites")]).then(([c, s]) => { state.config = c; state.sites = s; showHeader(c, s); loadPresets(); }).catch(() => {});
buildTree();
pollJobs();  // a sort started earlier (or in another tab) still shows its badge
}
