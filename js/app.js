// OSRS session planner: browser entry point. Reads public data only; nothing here touches the game client.
import { CONFIG } from "./config.js";
import { SKILL_PANEL_ORDER, xpForLevel } from "./levels.js";
import { fetchHiscores, normalizeRsn, LookupError } from "./hiscores.js";
import { buildRows, classifyEntry, DEFAULT_FILTERS, DEFAULT_SORT, SORT_KEYS, hoursToLevel, formatHours } from "./model.js";
import { deficitLabel } from "./requirements.js";
import { GEAR_STYLES, evaluateStyle, filterStyle, itemUrl, loadout, reqLabel } from "./gear.js";
import { TimerStore, cropOptions, formatDuration, formatMinutes, isReady, readyAt, remainingMs } from "./timers.js";
import { compact, full, clock, dateOnly } from "./format.js";
import { toCsv, downloadText } from "./exporter.js";
import { browserStorage, load, save, KEYS } from "./store.js";

const storage = browserStorage();
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
const safeUrl = (u) => (/^https:\/\//i.test(u ?? "") ? u : "#");

const prefs = load(storage, KEYS.prefs, {});
const SORTABLE = new Set([...Object.keys(SORT_KEYS), "hours"]);
const validSort = (v) => (v && SORTABLE.has(v.key) && (v.dir === "asc" || v.dir === "desc") ? v : null);
const savedFilters = load(storage, KEYS.filters, {});
const params = new URLSearchParams(location.search);

const state = {
  tab: ["xp", "gp", "gear", "runs"].includes(params.get("tab")) ? params.get("tab") : "xp",
  gearStyle: GEAR_STYLES.includes(params.get("style")) ? params.get("style") : "melee",
  account: null,
  accountState: "idle", // idle | loading | ready | error
  accountError: "",
  pendingRsn: "",
  data: { catalog: null, gear: null, patches: null },
  dataError: "",
  filters: {
    xp: { ...DEFAULT_FILTERS, ...savedFilters.xp },
    gp: { ...DEFAULT_FILTERS, ...savedFilters.gp },
    gear: { usableOnly: true, ...savedFilters.gear },
  },
  query: { xp: "", gp: "", gear: "" },
  mode: prefs.mode === "hide" ? "hide" : "dim",
  quests: load(storage, KEYS.quests, {}),
  recent: load(storage, KEYS.recent, []).filter((n) => typeof n === "string").slice(0, 6),
  sort: { xp: validSort(prefs.sort?.xp) ?? DEFAULT_SORT, gp: validSort(prefs.sort?.gp) ?? DEFAULT_SORT },
  drawerId: null,
  drawerNeed: "",
  lastFocus: null,
};

const timers = new TimerStore(storage);
const notified = new Set(timers.list().filter((t) => isReady(t, Date.now())).map((t) => t.id));
const runForm = { patchId: "herb", cropIndex: 0 };

/* Helpers ------------------------------------------------------------------ */

const questKey = () => (state.account ? state.account.rsn.toLowerCase() : null);
const questMarks = () => (questKey() ? state.quests[questKey()] ?? {} : {});
const ctxFor = (tab) => ({
  account: state.account,
  quests: questMarks(),
  filters: state.filters[tab],
  query: state.query[tab],
  mode: state.mode,
  sort: state.sort[tab] ?? DEFAULT_SORT,
  sortExtra: { hours: (r) => { const t = targetFor(r.entry); return t == null ? null : hoursToLevel(r.entry, state.account, r.rate, t); } },
});

const persistFilters = () => save(storage, KEYS.filters, state.filters);
// A proxy URL saved in this browser wins over js/config.js, so a deployment can be tested before it is committed.
const proxyUrl = () => (/^https:\/\//i.test(prefs.proxyUrl ?? "") ? prefs.proxyUrl : CONFIG.hiscoresProxyUrl);
const persistPrefs = () => save(storage, KEYS.prefs, prefs);

function syncUrl() {
  const p = new URLSearchParams();
  if (state.account) p.set("rsn", state.account.rsn);
  if (state.tab !== "xp") p.set("tab", state.tab);
  if (state.tab === "gear" && state.gearStyle !== "melee") p.set("style", state.gearStyle);
  const qs = p.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

function needAttr(skills) {
  return skills.map((s) => `${s.skill}:${s.level}:${s.kind === "recommended" ? "rec" : "req"}`).join(",");
}

/* Callouts in the GitHub alert style (NOTE, TIP, IMPORTANT, WARNING, CAUTION) of the markdown-design skill. */
const ALERT_LABEL = { note: "Note", tip: "Tip", important: "Important", warning: "Warning", caution: "Caution" };
function alertBox(kind, html, extra = "") {
  return `<div class="alert ${kind}" ${extra}><span class="alert-label">${ALERT_LABEL[kind]}</span><div>${html}</div></div>`;
}

/** Fraction of the way from the current level to the next, for the skill tile progress bar. */
function levelProgress(skill) {
  if (!skill || skill.level >= 99) return 1;
  const lo = xpForLevel(skill.level);
  const hi = xpForLevel(skill.level + 1);
  return Math.max(0, Math.min(1, ((skill.xp ?? lo) - lo) / (hi - lo)));
}

/* Account ------------------------------------------------------------------ */

function remember(rsn) {
  state.recent = [rsn, ...state.recent.filter((n) => n.toLowerCase() !== rsn.toLowerCase())].slice(0, 6);
  save(storage, KEYS.recent, state.recent);
}

async function lookup(name) {
  const v = normalizeRsn(name);
  if (!v.ok) {
    state.accountState = "error";
    state.accountError = v.error;
    renderAll();
    return;
  }
  state.accountState = "loading";
  state.pendingRsn = v.rsn;
  renderAccount();
  try {
    const account = await fetchHiscores(v.rsn, {
      directBase: CONFIG.hiscoresDirectUrl,
      proxyUrl: proxyUrl(),
    });
    if (state.pendingRsn !== v.rsn) return;
    state.account = account;
    state.accountState = "ready";
    state.accountError = "";
    remember(account.rsn);
  } catch (err) {
    if (state.pendingRsn !== v.rsn) return;
    state.account = null;
    state.accountState = "error";
    state.accountError = err instanceof LookupError ? err.message : "The lookup failed unexpectedly. Try again.";
  }
  $("#rsn").value = state.account ? state.account.rsn : v.rsn;
  syncUrl();
  renderAll();
}

function renderAccount() {
  const el = $("#account");
  const a = state.account;
  let body;
  if (state.accountState === "loading") {
    body = `<h2>Looking up ${esc(state.pendingRsn)}</h2><p class="hint">Fetching the latest hiscores.</p>`;
  } else if (a) {
    body = `
      <h2>${esc(a.rsn)}</h2>
      <div class="vitals">
        <div><b class="num">${a.combat}</b><span>Combat level</span></div>
        <div><b class="num">${full(a.overall.level)}</b><span>Total level</span></div>
      </div>`;
  } else {
    body = `
      <div class="empty">
        <h2>No player loaded</h2>
        <p>Look up a player to check requirements, see which methods are unlocked and find the best gear that account can wear.</p>
      </div>`;
  }
  const errorHtml = state.accountState === "error" ? `<p class="error" role="alert">${esc(state.accountError)}</p>` : "";
  const compactScreen = window.matchMedia?.("(max-width: 960px)").matches;
  const skills = `<details class="skillbox" ${compactScreen ? "" : "open"}><summary>Skill levels</summary><ul class="skills" aria-label="Skill levels">${SKILL_PANEL_ORDER.map((s) => `
      <li class="sk" data-skill="${esc(s)}" title="${esc(s)}">
        <span class="sk-name">${esc(s)}</span>
        <span class="sk-lv">${a ? a.skills[s].level : "–"}</span>
        <span class="sk-need"></span>
        ${a ? `<span class="sk-bar" aria-hidden="true"><i style="width:${(levelProgress(a.skills[s]) * 100).toFixed(1)}%"></i></span>` : ""}
      </li>`).join("")}</ul></details>`;
  const meta = a ? `
      <div class="meta">
        <span>Fetched ${clock(a.fetchedAt)}${a.via === "proxy" ? " via proxy" : ""}</span>
        <button class="btn small" data-action="refresh" type="button">Refresh</button>
      </div>
      ${a.missingSkills.length ? `<p class="hint" style="margin-top:8px">The hiscores response had no entry for ${esc(a.missingSkills.join(", "))}; those show as level 1.</p>` : ""}` : "";
  el.innerHTML = body + errorHtml + skills + meta + connectionBox();
  renderQuests();
  renderFreshness();
}

function connectionBox() {
  const current = proxyUrl();
  const open = !current || (state.accountState === "error" && /proxy|browser/i.test(state.accountError));
  const source = prefs.proxyUrl ? "saved in this browser" : current ? "from js/config.js" : "not set";
  return `
    <details class="conn" ${open ? "open" : ""}>
      <summary>Connection</summary>
      ${alertBox(current ? "note" : "important", `The hiscores send no CORS header, so lookups go through your proxy (proxy/cloudflare-worker.js). Proxy: ${esc(source)}.`)}
      <form class="conn-form" data-form="proxy">
        <label class="sr" for="proxy-url">Proxy URL</label>
        <input id="proxy-url" type="url" placeholder="https://your-worker.workers.dev" value="${esc(prefs.proxyUrl ?? "")}" spellcheck="false">
        <button class="btn small" type="submit">Save</button>
        ${prefs.proxyUrl ? `<button class="btn small" type="button" data-action="clear-proxy">Reset</button>` : ""}
      </form>
    </details>`;
}

function questNames() {
  const names = new Set();
  for (const e of [...(state.data.catalog?.xp ?? []), ...(state.data.catalog?.gp ?? [])]) {
    for (const q of e.requirements?.quests ?? []) names.add(q);
    for (const d of e.requirements?.diaries ?? []) names.add(d);
  }
  return [...names].sort((a, b) => a.localeCompare(b));
}

function renderQuests() {
  const el = $("#quests");
  const names = questNames();
  if (!names.length) { el.hidden = true; return; }
  el.hidden = false;
  if (!state.account) {
    el.innerHTML = `<h3 style="font-size:15px">Quests and diaries</h3><p>Look up a player, then tick what they have finished. Skills decide which methods unlock; quests are shown as notes.</p>`;
    return;
  }
  const marks = questMarks();
  el.innerHTML = `
    <details>
      <summary>Quests and diaries (${names.filter((n) => marks[n]).length} of ${names.length} done)</summary>
      <p>The hiscores do not include quest progress. Tick what ${esc(state.account.rsn)} has finished; this is saved in your browser only.</p>
      <ul>${names.map((n) => `
        <li><label><input type="checkbox" data-action="quest" data-name="${esc(n)}" ${marks[n] ? "checked" : ""}> ${esc(n)}</label></li>`).join("")}
      </ul>
    </details>`;
}

function renderRecent() {
  $("#recent").innerHTML = state.recent
    .map((n) => `<button type="button" data-action="recent" data-name="${esc(n)}">${esc(n)}</button>`)
    .join("");
}

function renderFreshness() {
  const meta = state.data.catalog?.meta;
  const parts = [];
  if (meta?.generated_at) parts.push(`Method data built ${dateOnly(meta.generated_at)}.`);
  if (state.account) parts.push(`Stats fetched ${clock(state.account.fetchedAt)} and refreshed every time this page opens.`);
  $("#freshness").textContent = parts.join(" ");
}

function renderBanner() {
  const el = $("#banner");
  const meta = state.data.catalog?.meta;
  if (state.dataError) {
    el.className = "banner error";
    el.innerHTML = alertBox("caution", esc(state.dataError));
    el.hidden = false;
  } else if (meta && meta.source !== "wiki") {
    el.className = "banner";
    el.innerHTML = alertBox("warning", esc(meta.banner || "Sample data is loaded. Run the Refresh data workflow to load the full wiki catalog."));
    el.hidden = false;
  } else {
    el.hidden = true;
  }
}

/* Tabs and toolbar ---------------------------------------------------------- */

function renderTabs() {
  document.body.dataset.tab = state.tab;
  for (const b of $$(".tabs button")) {
    const on = b.dataset.tab === state.tab;
    b.setAttribute("aria-selected", String(on));
  }
}

function modeSeg() {
  return `<div class="seg" role="group" aria-label="Outside the filters">
    <button type="button" data-action="mode" data-mode="dim" aria-pressed="${state.mode === "dim"}">Grey out</button>
    <button type="button" data-action="mode" data-mode="hide" aria-pressed="${state.mode === "hide"}">Hide</button>
  </div>`;
}

function renderToolbar() {
  const el = $("#toolbar");
  const tab = state.tab;
  if (tab === "runs") { el.innerHTML = ""; el.hidden = true; return; }
  el.hidden = false;

  const searchLabel = { xp: "Search XP methods", gp: "Search GP methods", gear: "Search gear" }[tab];
  const search = `
    <div class="search">
      <label class="sr" for="q">${searchLabel}</label>
      <input id="q" type="text" data-bind="query" placeholder="${searchLabel}" value="${esc(state.query[tab])}">
    </div>`;

  if (tab === "gear") {
    const f = state.filters.gear;
    el.innerHTML = `
      <div class="styles" role="group" aria-label="Combat style">
        ${GEAR_STYLES.map((s) => `<button type="button" data-action="style" data-style="${s}" aria-pressed="${state.gearStyle === s}">${esc(state.data.gear?.styles?.[s]?.label ?? s)}</button>`).join("")}
      </div>
      ${search}
      <label class="check"><input type="checkbox" data-bind="f.usableOnly" ${f.usableOnly ? "checked" : ""}> Usable only</label>
      ${modeSeg()}
      <span class="spacer"></span>
      <button type="button" class="btn" data-action="export">Export CSV</button>`;
    return;
  }

  const f = state.filters[tab];
  const rateLabel = tab === "xp" ? "Min XP/hr" : "Min GP/hr";
  const select = tab === "xp"
    ? `<label class="field">Skill <select data-bind="f.skill"><option value="">All skills</option>${
        [...new Set((state.data.catalog?.xp ?? []).map((e) => e.skill))].sort().map((s) => `<option ${f.skill === s ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>`
    : `<label class="field">Category <select data-bind="f.category"><option value="">All categories</option>${
        [...new Set((state.data.catalog?.gp ?? []).map((e) => e.category).filter(Boolean))].sort().map((c) => `<option ${f.category === c ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>`;

  el.innerHTML = `
    ${search}
    <label class="check"><input type="checkbox" data-bind="f.qualifiedOnly" ${f.qualifiedOnly ? "checked" : ""}> Qualified only</label>
    <label class="check"><input type="checkbox" data-bind="f.windowOn" ${f.windowOn ? "checked" : ""}> Within last</label>
    <label class="field narrow"><input type="number" min="1" max="98" data-bind="f.windowLevels" value="${f.windowLevels}" aria-label="Number of levels"><span>levels</span></label>
    <label class="field">${rateLabel} <input type="number" min="0" step="${tab === "xp" ? 1000 : 100000}" data-bind="f.minRate" value="${f.minRate || ""}" placeholder="0"></label>
    ${tab === "xp" ? `<label class="field">Target level <input type="number" min="2" max="99" data-bind="f.targetLevel" value="${f.targetLevel || ""}" placeholder="next" aria-describedby="target-hint"></label><span id="target-hint" class="sr">Leave empty to show the time to each skill's next level.</span>` : ""}
    ${select}
    ${modeSeg()}
    <span class="spacer"></span>
    <button type="button" class="btn" data-action="export">Export CSV</button>`;
}

/* Method tables --------------------------------------------------------------- */

function reqChips(ev, max = 3) {
  const chips = [
    ...ev.skills.map((s) => {
      const cls = s.kind === "recommended" ? "rec" : s.ok === true ? "ok" : s.ok === false ? "bad" : "";
      const base = s.kind === "recommended" ? "Recommended, not required" : s.ok == null ? "Required" : `Required, you have ${s.have}`;
      const title = s.note ? `${base}: ${s.note}` : base;
      return `<span class="chip ${cls}" title="${esc(title)}">${esc(s.skill)} ${s.level}</span>`;
    }),
    ...ev.quests.map((q) => `<span class="chip quest ${q.status === "done" ? "done" : ""}" title="Quest${q.status === "done" ? " (done)" : ""}">${esc(q.name)}</span>`),
    ...ev.diaries.map((d) => `<span class="chip quest ${d.status === "done" ? "done" : ""}" title="Achievement diary">${esc(d.name)}</span>`),
  ];
  if (!chips.length) return `<span class="hint">None listed</span>`;
  const more = chips.length - max;
  return `<div class="chips">${chips.slice(0, max).join("")}${more > 0 ? `<span class="chip more">+${more}</span>` : ""}</div>`;
}

function statusCell(row) {
  const labels = { qualified: "Qualified", past: "Past this range", unknown: "Not checked" };
  let text = labels[row.status];
  if (row.status === "locked") text = deficitLabel(row.evaluation.unmet);
  const notes = row.reasons.filter((r) => r.code !== "locked").map((r) => r.label);
  return `<td class="c-status"><span class="status ${row.status}"><i class="dot" aria-hidden="true"></i>${esc(text)}</span>${notes.map((n) => `<span class="dimnote">${esc(n)}</span>`).join("")}</td>`;
}

function levelsLabel(e) {
  if (e.min_level == null) return "—";
  return e.max_level != null ? `${e.min_level}–${e.max_level}` : `${e.min_level}+`;
}

function categoryLabel(e) {
  return [e.category, e.subcategory].filter(Boolean).join(" / ");
}

function methodRow(row, tab) {
  const e = row.entry;
  const rateSub = tab !== "xp" ? ""
    : Array.isArray(e.xp_hr_by_level) && state.account ? `<span class="rate-sub">at level ${state.account.skills[e.skill].level}</span>`
      : Array.isArray(e.xp_hr_by_level) ? `<span class="rate-sub">best listed</span>`
        : e.rate_basis ? `<span class="rate-sub">${esc(e.rate_basis)}</span>` : "";
  const first = tab === "xp"
    ? `<td class="num">${esc(levelsLabel(e))}</td>`
    : `<td>${esc(categoryLabel(e))}</td>`;
  const secondRate = tab === "xp"
    ? `<td class="r"><span class="rate" title="${esc(full(e.gp_hr))}">${compact(e.gp_hr)}</span></td>`
    : `<td>${esc(e.intensity ?? "—")}</td>`;
  const sub = tab === "xp" ? esc(e.skill) : e.members === false ? "Free-to-play" : e.members ? "Members" : "";
  return `
    <tr class="${row.dim ? "is-dim" : ""}" data-id="${esc(e.id)}" data-need="${esc(needAttr(row.evaluation.skills))}">
      <td class="c-name"><button type="button" class="name" data-action="open" data-id="${esc(e.id)}">${esc(e.name)}</button><span class="sub">${sub}</span></td>
      ${first}
      <td class="r"><span class="rate" title="${esc(full(row.rate))}">${compact(row.rate)}</span>${rateSub}</td>
      ${tab === "xp" ? hoursCell(row) : ""}
      ${secondRate}
      <td>${reqChips(row.evaluation)}</td>
      ${statusCell(row)}
    </tr>`;
}

function targetFor(e) {
  const t = state.filters.xp.targetLevel;
  if (!state.account) return null;
  const have = state.account.skills[e.skill]?.level ?? 1;
  return t && t > have ? t : have >= 99 ? null : have + 1;
}

function hoursCell(row) {
  const e = row.entry;
  const target = targetFor(e);
  if (!state.account || target == null) return `<td class="r"><span class="hint">—</span></td>`;
  const h = hoursToLevel(e, state.account, row.rate, target);
  return `<td class="r"><span class="hours num" title="At a constant ${esc(full(row.rate))} XP/hr">${esc(formatHours(h))}</span><span class="rate-sub">to ${target}</span></td>`;
}

function sortHeader(tab, label, key, cls, title) {
  const sort = state.sort[tab] ?? DEFAULT_SORT;
  const on = sort.key === key;
  const aria = on ? (sort.dir === "asc" ? "ascending" : "descending") : "none";
  return `<th class="${cls}" aria-sort="${aria}"${title ? ` title="${esc(title)}"` : ""}><button type="button" class="sorter${on ? " on" : ""}" data-action="sort" data-key="${key}">${esc(label)}<span class="arrow" aria-hidden="true">${on ? (sort.dir === "asc" ? "\u2191" : "\u2193") : "\u2195"}</span></button></th>`;
}

/** Key numbers above a method table, taken only from the rows shown (show, then tell). */
function kpiStrip(tab, rows) {
  if (!state.account || !rows.length) return "";
  const open = rows.filter((r) => r.status === "qualified" && !r.dim);
  const best = open.reduce((b, r) => ((r.rate ?? -1) > (b?.rate ?? -1) ? r : b), null);
  const tiles = [
    { value: `${full(open.length)}<small> / ${full(rows.length)}</small>`, label: "Qualified and inside your filters" },
    best ? { value: compact(best.rate), label: `Best ${tab === "xp" ? "XP" : "GP"}/hr: ${esc(best.entry.name)}` } : null,
  ];
  if (tab === "xp") {
    const quick = open
      .map((r) => ({ r, h: hoursToLevel(r.entry, state.account, r.rate, targetFor(r.entry)) }))
      .filter((x) => x.h > 0)
      .reduce((b, x) => (!b || x.h < b.h ? x : b), null);
    if (quick) tiles.push({ value: esc(formatHours(quick.h)), label: `Quickest level: ${esc(quick.r.entry.skill)} ${targetFor(quick.r.entry)} via ${esc(quick.r.entry.name)}` });
  } else {
    const low = open.filter((r) => /low/i.test(r.entry.intensity ?? "")).reduce((b, r) => ((r.rate ?? -1) > (b?.rate ?? -1) ? r : b), null);
    if (low) tiles.push({ value: compact(low.rate), label: `Best low-intensity: ${esc(low.entry.name)}` });
  }
  return `<div class="kpis">${tiles.filter(Boolean).map((t) => `<div class="kpi"><b class="num">${t.value}</b><span>${t.label}</span></div>`).join("")}</div>`;
}

function renderMethods(tab) {
  const entries = state.data.catalog?.[tab] ?? [];
  if (!state.data.catalog) return `<div class="empty-state"><h3>Loading methods</h3><p>Fetching the method catalog.</p></div>`;
  if (!entries.length) {
    return `<div class="empty-state"><h3>No ${tab === "xp" ? "XP" : "GP"} methods in the catalog yet</h3><p>Run the Refresh data workflow in GitHub Actions to build the catalog from the wiki.</p></div>`;
  }
  const rows = buildRows(entries, ctxFor(tab));
  const dimmed = rows.filter((r) => r.dim).length;
  const hint = state.account ? "" : " Look up a player to check requirements.";
  const kpis = kpiStrip(tab, rows);
  const count = `${kpis}<p class="count">${rows.length} method${rows.length === 1 ? "" : "s"} shown${state.mode === "dim" && dimmed ? `, ${dimmed} outside your filters` : ""}.${hint}</p>`;
  if (!rows.length) {
    return `${count}<div class="empty-state"><h3>Nothing matches</h3><p>Clear the search, switch filters from Hide to Grey out, or turn off Qualified only.</p></div>`;
  }
  const th = (label, key, cls = "", title = "") => sortHeader(tab, label, key, cls, title);
  const head = tab === "xp"
    ? `<tr>${th("Method", "name")}${th("Levels", "level")}${th("XP/hr", "rate", "r")}${th("Time", "hours", "r", "Hours at this rate from your current XP")}${th("GP/hr", "gp", "r")}<th>Requirements</th><th>Status</th></tr>`
    : `<tr>${th("Method", "name")}${th("Category", "category")}${th("GP/hr", "rate", "r")}${th("Intensity", "intensity")}<th>Requirements</th><th>Status</th></tr>`;
  return `${count}<div class="tablewrap"><table class="methods"><thead>${head}</thead><tbody>${rows.map((r) => methodRow(r, tab)).join("")}</tbody></table></div>`;
}

/* Gear -------------------------------------------------------------------------- */

function gearItem(item, best) {
  const classes = ["item", item.state, best ? "best" : "", item.dim ? "dim" : ""].filter(Boolean).join(" ");
  let stateLine = "";
  if (best) stateLine = `<span class="state">Best you can use</span>`;
  else if (item.state === "usable") stateLine = `<span class="state">You can use this</span>`;
  else if (item.state === "locked") {
    const worst = item.missing.map((m) => `${m.skill} ${m.level} (you ${m.have})`).join(", ");
    stateLine = `<span class="state">Needs ${esc(worst)}</span>`;
  }
  const notes = [...(item.two_handed ? ["Two-handed"] : []), ...(item.notes ?? [])];
  return `
    <div class="${classes}" data-need="${esc(needAttr((item.reqs ?? []).map((r) => ({ ...r, kind: "required" }))))}">
      <a href="${esc(itemUrl(CONFIG.wikiBase, item.name))}" target="_blank" rel="noopener">${esc(item.name)}</a>
      <span class="req">${esc(reqLabel(item.reqs))}</span>
      ${notes.map((n) => `<span class="note">${esc(n)}</span>`).join("")}
      ${stateLine}
    </div>`;
}

function bisTable() {
  const rows = loadout(evaluateStyle(state.data.gear, state.gearStyle, state.account));
  const label = state.data.gear?.styles?.[state.gearStyle]?.label ?? state.gearStyle;
  const link = (i) => `<a href="${esc(itemUrl(CONFIG.wikiBase, i.name))}" target="_blank" rel="noopener">${esc(i.name)}</a>`;
  const body = rows.map((r) => {
    const best = state.account
      ? (r.best ? `${link(r.best)}${r.isBis ? ` <span class="tag ok">Best in slot</span>` : ""}` : `<span class="hint">Nothing listed is usable yet</span>`)
      : link(r.top);
    const next = !state.account ? `<span class="hint">Look up a player</span>`
      : r.next ? `${link(r.next)}<span class="sub">${esc(r.next.missing.map((m) => `${m.skill} ${m.level} (you ${m.have})`).join(", "))}</span>`
        : r.isBis ? `<span class="hint">None, already best</span>` : `<span class="hint">—</span>`;
    const gap = state.account && r.next ? `<span class="num">${r.nextGap}</span>` : `<span class="hint">—</span>`;
    return `<tr><th scope="row">${esc(r.slot)}</th><td>${best}</td><td>${next}</td><td class="r">${gap}</td></tr>`;
  }).join("");
  return `
    <section class="bis" aria-label="Best in slot">
      <div class="tablewrap"><table class="methods bis-table">
        <caption>${esc(label)} loadout${state.account ? ` for ${esc(state.account.rsn)}` : ", overall best"}</caption>
        <thead><tr><th>Slot</th><th>${state.account ? "Best you can use" : "Best in slot"}</th><th>Next upgrade</th><th class="r" title="Total skill levels still needed for the next upgrade">Levels short</th></tr></thead>
        <tbody>${body}</tbody>
      </table></div>
    </section>`;
}

function renderGear() {
  if (!state.data.gear) return `<div class="empty-state"><h3>Loading gear</h3></div>`;
  const f = state.filters.gear;
  const slots = filterStyle(evaluateStyle(state.data.gear, state.gearStyle, state.account), {
    query: state.query.gear, usableOnly: f.usableOnly && Boolean(state.account), mode: state.mode,
  });
  const note = state.data.gear.meta?.note ? alertBox("note", `${esc(state.data.gear.meta.note)} Quests and diaries are shown as notes and never block an item.${state.account ? "" : " Look up a player to see which items they can wear."}`, 'style="margin-bottom:14px"') : "";
  if (!slots.length) return `${note}<div class="empty-state"><h3>No gear matches</h3><p>Clear the search or turn off Usable only.</p></div>`;
  return `${note}${bisTable()}<h3 class="ladder-head">Ladders, best first</h3><div class="gear">${slots.map((g) => `
    <section class="slot"><h3>${esc(g.slot)}</h3><div class="items">${g.items.map((i, idx) => gearItem(i, idx === g.bestIndex)).join("")}</div></section>`).join("")}</div>`;
}

/* Runs -------------------------------------------------------------------------- */

function parseClock(hhmm, now) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm ?? "");
  if (!m) return now;
  const d = new Date(now);
  d.setHours(Number(m[1]), Number(m[2]), 0, 0);
  let t = d.getTime();
  if (t > now + 60_000) t -= 86_400_000; // a later clock time means yesterday
  return t;
}

function timerCard(t, now) {
  const ready = isReady(t, now);
  const when = `${t.kind === "birdhouse" ? "Ready at" : "Ready by"} ${clock(readyAt(t))}`;
  return `
    <article class="timer ${ready ? "ready" : ""}" data-timer="${esc(t.id)}">
      <div><div class="label">${esc(t.label)}</div><div class="when">${esc(when)}${t.note ? `, ${esc(t.note)}` : ""}</div></div>
      <div class="left" aria-live="off">${ready ? "Ready" : formatDuration(remainingMs(t, now))}</div>
      <div class="bar" aria-hidden="true"><i></i></div>
      <div class="acts"><button class="btn small" type="button" data-action="remove-timer" data-id="${esc(t.id)}">${ready ? "Done" : "Cancel"}</button></div>
    </article>`;
}

function renderRuns() {
  const patches = state.data.patches;
  if (!patches) return `<div class="empty-state"><h3>Loading timers</h3></div>`;
  const patch = patches.patches.find((p) => p.id === runForm.patchId) ?? patches.patches[0];
  const options = cropOptions(patches).filter((o) => o.patchId === patch.id);
  const choice = options[runForm.cropIndex] ?? options[0];
  const nowHm = new Date().toTimeString().slice(0, 5);
  const list = timers.list();
  const now = Date.now();
  return `
    <div class="runs">
      <div class="stack">
        <section class="card">
          <h3>Birdhouse run</h3>
          <p class="hint" style="margin-bottom:10px">Four houses, each ready about ${formatMinutes(patches.birdhouse.minutes)} after it is placed. Use the time you placed the last one.</p>
          <div class="formrow"><label for="bh-time">Placed at</label><input id="bh-time" type="time" value="${nowHm}"></div>
          <div class="btnrow">
            <button class="btn primary" type="button" data-action="start-birdhouse" data-when="now">Placed just now</button>
            <button class="btn" type="button" data-action="start-birdhouse" data-when="at">Use the time above</button>
          </div>
        </section>
        <section class="card">
          <h3>Farm run</h3>
          <div class="formrow"><label for="fr-patch">Patch type</label>
            <select id="fr-patch" data-bind="run.patch">${patches.patches.map((p) => `<option value="${esc(p.id)}" ${p.id === patch.id ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></div>
          <div class="formrow"><label for="fr-crop">Crop</label>
            <select id="fr-crop" data-bind="run.crop">${options.map((o, i) => `<option value="${i}" ${o === choice ? "selected" : ""}>${esc(o.crop)} (${formatMinutes(o.minutes)})</option>`).join("")}</select></div>
          <div class="formrow"><label for="fr-time">Planted at</label><input id="fr-time" type="time" value="${nowHm}"></div>
          <div class="btnrow">
            <button class="btn primary" type="button" data-action="start-farm" data-when="now">Planted just now</button>
            <button class="btn" type="button" data-action="start-farm" data-when="at">Use the time above</button>
          </div>
          <div style="margin-top:12px">${alertBox("tip", esc(patches.note))}</div>
        </section>
      </div>
      <section>
        <div class="btnrow" style="justify-content:space-between;align-items:center;margin-bottom:10px">
          <p class="count" style="margin:0">${list.length ? `${list.length} timer${list.length === 1 ? "" : "s"}, stored in this browser only.` : "Active timers"}</p>
          <div class="btnrow">
            ${typeof Notification !== "undefined" && Notification.permission === "default" ? `<button class="btn small" type="button" data-action="notify">Notify me when ready</button>` : ""}
            ${list.some((t) => isReady(t, now)) ? `<button class="btn small" type="button" data-action="clear-ready">Clear finished</button>` : ""}
          </div>
        </div>
        <div class="timerlist" id="timerlist">${list.length ? list.map((t) => timerCard(t, now)).join("") : `<div class="empty-state"><h3>No timers running</h3><p>Start a birdhouse or farm run and the ready time appears here. Timers keep counting while this tab is open.</p></div>`}</div>
      </section>
    </div>`;
}

function tickTimers() {
  const now = Date.now();
  let readyCount = 0;
  for (const t of timers.list()) {
    const ready = isReady(t, now);
    if (ready) {
      readyCount += 1;
      if (!notified.has(t.id)) {
        notified.add(t.id);
        if (typeof Notification !== "undefined" && Notification.permission === "granted") {
          try { new Notification(`${t.label} is ready`, { body: "Time to collect." }); } catch { /* ignore */ }
        }
        if (state.tab === "runs") renderView();
      }
    }
    const card = $(`[data-timer="${CSS.escape(t.id)}"]`);
    if (!card) continue;
    $(".left", card).textContent = ready ? "Ready" : formatDuration(remainingMs(t, now));
    const pct = Math.min(100, ((now - t.startedAt) / (t.minutes * 60000)) * 100);
    $(".bar i", card).style.width = `${pct}%`;
  }
  document.title = readyCount ? `(${readyCount} ready) OSRS session planner` : "OSRS session planner";
}

/* Drawer -------------------------------------------------------------------------- */

function renderDrawer() {
  const el = $("#drawer");
  const old = $(".scrim");
  if (old) old.remove();
  const id = state.drawerId;
  const entry = id ? [...(state.data.catalog?.xp ?? []), ...(state.data.catalog?.gp ?? [])].find((e) => e.id === id) : null;
  if (!entry) { el.hidden = true; el.innerHTML = ""; state.drawerNeed = ""; clearHighlight(); return; }

  const cls = classifyEntry(entry, ctxFor(entry.type));
  const ev = cls.evaluation;
  const marks = questMarks();
  const rates = entry.type === "xp"
    ? `<div><b>${compact(cls.rate)}</b><span>XP per hour${Array.isArray(entry.xp_hr_by_level) && state.account ? ` at level ${state.account.skills[entry.skill].level}` : entry.rate_basis ? ` ${esc(entry.rate_basis)}` : ""}</span></div>
       ${entry.gp_hr != null ? `<div><b>${compact(entry.gp_hr)}</b><span>GP per hour</span></div>` : ""}
       ${drawerHours(entry, cls.rate)}`
    : `<div><b>${compact(entry.gp_hr)}</b><span>GP per hour</span></div>`;
  const li = (s) => {
    const cls2 = s.ok == null ? "" : s.ok ? "ok" : "bad";
    const have = s.ok == null ? "" : `you have ${s.have}`;
    return `<li class="${cls2}"><span>${esc(s.skill)} ${s.level}${s.kind === "recommended" ? " (recommended)" : ""}${s.note ? ` <small class="hint">${esc(s.note)}</small>` : ""}</span><span class="have">${esc(have)}</span></li>`;
  };
  const questLi = (q, kind) => `
    <li><label style="display:flex;gap:8px;align-items:center;width:100%"><input type="checkbox" data-action="quest" data-name="${esc(q.name)}" ${marks[q.name] ? "checked" : ""} ${state.account ? "" : "disabled"}> <span>${esc(q.name)}${kind === "diary" ? ` <span class="have">diary</span>` : ""}</span></label></li>`;
  const list = (items) => items.length ? `<ul class="plain">${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : "";

  el.innerHTML = `
    <button class="btn small close" type="button" data-action="close-drawer" aria-label="Close details">Close</button>
    <h2>${esc(entry.name)}</h2>
    <p class="hint">${esc(entry.type === "xp" ? entry.skill : categoryLabel(entry) || "Money making")}${entry.members === false ? ", free-to-play" : entry.members ? ", members" : ""}</p>
    <div class="ratebox">${rates}</div>
    ${entry.assumption ? `<div style="margin-top:12px">${alertBox("note", esc(entry.assumption))}</div>` : ""}
    <section>
      <h3>Skills</h3>
      ${ev.skills.length ? `<ul class="reqlist">${ev.skills.map(li).join("")}</ul>` : `<p class="hint">No skill requirements listed.</p>`}
    </section>
    ${ev.quests.length || ev.diaries.length ? `<section><h3>Quests and diaries</h3><ul class="reqlist">${ev.quests.map((q) => questLi(q, "quest")).join("")}${ev.diaries.map((d) => questLi(d, "diary")).join("")}</ul>${state.account ? "" : `<p class="hint" style="margin-top:6px">Look up a player to tick these off.</p>`}</section>` : ""}
    ${ev.items.length ? `<section><h3>Items</h3>${list(ev.items)}</section>` : ""}
    ${ev.other.length ? `<section><h3>Other requirements</h3>${list(ev.other)}</section>` : ""}
    ${entry.notes ? `<section><h3>Notes from the wiki</h3><p>${esc(entry.notes)}</p></section>` : ""}
    <section>
      <h3>Wiki guides</h3>
      <div class="linkrow">
        ${entry.url ? `<a class="btn small" href="${esc(safeUrl(entry.url))}" target="_blank" rel="noopener">Method guide</a>` : ""}
        ${entry.strategy_url ? `<a class="btn small" href="${esc(safeUrl(entry.strategy_url))}" target="_blank" rel="noopener">Combat guide</a>` : ""}
        ${entry.style ? `<button class="btn small" type="button" data-action="see-gear" data-style="${esc(entry.style)}">Gear for ${esc(entry.style)}</button>` : ""}
      </div>
      ${entry.type === "gp" && !entry.strategy_url ? `<p class="hint" style="margin-top:6px">No combat guide is linked for this method.</p>` : ""}
    </section>`;
  el.hidden = false;
  el.classList.add("open");
  const scrim = document.createElement("div");
  scrim.className = "scrim";
  scrim.dataset.action = "close-drawer";
  document.body.appendChild(scrim);
  state.drawerNeed = needAttr(ev.skills);
  highlightNeeds(state.drawerNeed);
}

function drawerHours(entry, rate) {
  if (!state.account) return "";
  const have = state.account.skills[entry.skill]?.level ?? 1;
  if (have >= 99) return "";
  const targets = [...new Set([have + 1, state.filters.xp.targetLevel > have ? state.filters.xp.targetLevel : null, 99].filter(Boolean))];
  return targets.map((t) => `<div><b>${esc(formatHours(hoursToLevel(entry, state.account, rate, t)))}</b><span>to level ${t}</span></div>`).join("");
}

function openDrawer(id) {
  state.lastFocus = document.activeElement;
  state.drawerId = id;
  renderDrawer();
  $("#drawer .close")?.focus();
}

function closeDrawer() {
  state.drawerId = null;
  renderDrawer();
  state.lastFocus?.focus?.();
}

/* Skill highlight --------------------------------------------------------------------- */

function clearHighlight() {
  for (const li of $$(".sk[data-hl]")) {
    delete li.dataset.hl;
    $(".sk-need", li).textContent = "";
  }
}

function highlightNeeds(attr) {
  clearHighlight();
  if (!attr) return;
  for (const part of attr.split(",")) {
    const [skill, level, kind] = part.split(":");
    const li = $(`.sk[data-skill="${CSS.escape(skill)}"]`);
    if (!li) continue;
    const have = state.account ? state.account.skills[skill]?.level ?? 1 : null;
    li.dataset.hl = kind === "rec" ? "rec" : have == null ? "rec" : have >= Number(level) ? "ok" : "bad";
    $(".sk-need", li).textContent = `/${level}`;
  }
}

/* Export -------------------------------------------------------------------------------- */

function exportCsv() {
  const tab = state.tab;
  let csv;
  if (tab === "xp" || tab === "gp") {
    const rows = buildRows(state.data.catalog?.[tab] ?? [], ctxFor(tab));
    const reqText = (r) => [
      ...r.evaluation.skills.map((s) => `${s.skill} ${s.level}${s.kind === "recommended" ? " (recommended)" : ""}`),
      ...r.evaluation.quests.map((q) => `Quest: ${q.name}`),
      ...r.evaluation.diaries.map((d) => `Diary: ${d.name}`),
    ].join("; ");
    const status = (r) => (r.status === "locked" ? deficitLabel(r.evaluation.unmet) : r.status);
    const columns = tab === "xp"
      ? [
        { label: "Method", value: (r) => r.entry.name }, { label: "Skill", value: (r) => r.entry.skill },
        { label: "Min level", value: (r) => r.entry.min_level }, { label: "Max level", value: (r) => r.entry.max_level },
        { label: "XP per hour", value: (r) => r.rate },
        { label: "Hours to target", value: (r) => { const t = targetFor(r.entry); const h = t == null ? null : hoursToLevel(r.entry, state.account, r.rate, t); return h == null ? "" : h.toFixed(2); } },
        { label: "Target level", value: (r) => targetFor(r.entry) ?? "" },
        { label: "GP per hour", value: (r) => r.entry.gp_hr },
      ]
      : [
        { label: "Method", value: (r) => r.entry.name }, { label: "Category", value: (r) => r.entry.category }, { label: "Subcategory", value: (r) => r.entry.subcategory },
        { label: "GP per hour", value: (r) => r.rate }, { label: "Intensity", value: (r) => r.entry.intensity },
      ];
    columns.push(
      { label: "Requirements", value: reqText }, { label: "Status", value: status },
      { label: "Inside filters", value: (r) => (r.dim ? "no" : "yes") }, { label: "Wiki page", value: (r) => r.entry.url },
    );
    csv = toCsv(columns, rows);
  } else if (tab === "gear") {
    const slots = evaluateStyle(state.data.gear, state.gearStyle, state.account);
    const flat = slots.flatMap((g) => g.items.map((i, idx) => ({ slot: g.slot, item: i, best: idx === g.bestIndex })));
    csv = toCsv([
      { label: "Slot", value: (r) => r.slot }, { label: "Item", value: (r) => r.item.name },
      { label: "Requirements", value: (r) => reqLabel(r.item.reqs) },
      { label: "Notes", value: (r) => (r.item.notes ?? []).join("; ") },
      { label: "State", value: (r) => (r.best ? "best you can use" : r.item.state) },
    ], flat);
  } else {
    return;
  }
  const who = state.account ? state.account.rsn.replace(/\s+/g, "-") : "all";
  downloadText(`osrs-${tab}-${who}.csv`, csv);
}

/* Rendering -------------------------------------------------------------------------------- */

function renderView() {
  const el = $("#view");
  el.innerHTML = state.tab === "gear" ? renderGear() : state.tab === "runs" ? renderRuns() : renderMethods(state.tab);
  if (state.tab === "runs") tickTimers();
}

/** Replays the short fade-up of the content; used when the user navigates, not on every filter keystroke. */
function enterView() {
  const v = $("#view");
  v.classList.remove("enter");
  void v.offsetWidth;
  v.classList.add("enter");
}

function renderAll() {
  renderBanner();
  renderAccount();
  renderRecent();
  renderTabs();
  renderToolbar();
  renderView();
  renderDrawer();
}

/* Events ------------------------------------------------------------------------------------- */

document.addEventListener("click", (ev) => {
  const t = ev.target.closest("[data-action]");
  if (!t) return;
  const action = t.dataset.action;
  switch (action) {
    case "tab":
      state.tab = t.dataset.tab;
      state.drawerId = null;
      syncUrl();
      renderTabs(); renderToolbar(); renderView(); renderDrawer(); enterView();
      break;
    case "style":
      state.gearStyle = t.dataset.style;
      syncUrl(); renderToolbar(); renderView(); enterView();
      break;
    case "see-gear":
      state.tab = "gear"; state.gearStyle = t.dataset.style; state.drawerId = null;
      syncUrl(); renderTabs(); renderToolbar(); renderView(); renderDrawer(); enterView();
      break;
    case "mode":
      state.mode = t.dataset.mode; prefs.mode = state.mode; persistPrefs();
      renderToolbar(); renderView();
      break;
    case "open": openDrawer(t.dataset.id); break;
    case "close-drawer": closeDrawer(); break;
    case "recent": $("#rsn").value = t.dataset.name; lookup(t.dataset.name); break;
    case "refresh": if (state.account) lookup(state.account.rsn); break;
    case "export": exportCsv(); break;
    case "sort": {
      const tab = state.tab;
      const key = t.dataset.key;
      const cur = state.sort[tab] ?? DEFAULT_SORT;
      const firstDir = ["name", "category", "hours", "level"].includes(key) ? "asc" : "desc";
      state.sort[tab] = cur.key === key ? { key, dir: cur.dir === "asc" ? "desc" : "asc" } : { key, dir: firstDir };
      prefs.sort = state.sort; persistPrefs();
      renderView();
      $(`#view .sorter[data-key="${key}"]`)?.focus();
      break;
    }
    case "clear-proxy":
      delete prefs.proxyUrl; persistPrefs();
      if (state.account || state.pendingRsn) lookup(state.account?.rsn || state.pendingRsn); else renderAccount();
      break;
    case "quest": {
      const key = questKey();
      if (!key) break;
      const marks = { ...(state.quests[key] ?? {}) };
      if (t.checked) marks[t.dataset.name] = true; else delete marks[t.dataset.name];
      state.quests[key] = marks;
      save(storage, KEYS.quests, state.quests);
      renderQuests(); renderView();
      if (state.drawerId) renderDrawer();
      break;
    }
    case "start-birdhouse": {
      const now = Date.now();
      const at = t.dataset.when === "at" ? parseClock($("#bh-time")?.value, now) : now;
      timers.add({ kind: "birdhouse", label: "Birdhouse run", minutes: state.data.patches.birdhouse.minutes, startedAt: at });
      renderView();
      break;
    }
    case "start-farm": {
      const options = cropOptions(state.data.patches).filter((o) => o.patchId === runForm.patchId);
      const choice = options[runForm.cropIndex] ?? options[0];
      const now = Date.now();
      const at = t.dataset.when === "at" ? parseClock($("#fr-time")?.value, now) : now;
      timers.add({ kind: "farm", label: `${choice.patch} run`, note: choice.crop, minutes: choice.minutes, startedAt: at });
      renderView();
      break;
    }
    case "remove-timer": timers.remove(t.dataset.id); renderView(); break;
    case "clear-ready": timers.clearReady(); renderView(); break;
    case "notify":
      Notification.requestPermission().finally(() => renderView());
      break;
    default: break;
  }
});

document.addEventListener("input", (ev) => {
  const t = ev.target;
  const bind = t.dataset?.bind;
  if (!bind) return;
  if (bind === "query") {
    state.query[state.tab] = t.value;
    renderView();
  } else if (bind.startsWith("f.")) {
    const key = bind.slice(2);
    const f = state.filters[state.tab];
    f[key] = t.type === "checkbox" ? t.checked : t.type === "number" ? Math.max(0, Number(t.value) || 0) : t.value;
    if (key === "windowLevels" && !f.windowLevels) f.windowLevels = 10;
    persistFilters();
    renderView();
  }
});

document.addEventListener("change", (ev) => {
  const t = ev.target;
  const bind = t.dataset?.bind;
  if (bind === "run.patch") { runForm.patchId = t.value; runForm.cropIndex = 0; renderView(); }
  if (bind === "run.crop") { runForm.cropIndex = Number(t.value) || 0; }
});

const tableEvents = (ev) => {
  const row = ev.target.closest?.("tr[data-id], .item[data-need]");
  if (row && $("#view").contains(row)) highlightNeeds(row.dataset.need);
};
$("#view").addEventListener("mouseover", tableEvents);
$("#view").addEventListener("focusin", tableEvents);
$("#view").addEventListener("mouseout", () => {
  if (state.drawerId) highlightNeeds(state.drawerNeed); else clearHighlight();
});

document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape" && state.drawerId) closeDrawer();
  if (ev.key === "/" && !/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName ?? "")) {
    const q = $("#q");
    if (q) { ev.preventDefault(); q.focus(); }
  }
});

document.addEventListener("submit", (ev) => {
  if (ev.target.dataset?.form !== "proxy") return;
  ev.preventDefault();
  const value = $("#proxy-url").value.trim();
  if (value && !/^https:\/\/[^\s]+$/i.test(value)) {
    state.accountState = "error";
    state.accountError = "The proxy URL must start with https://.";
    renderAccount();
    return;
  }
  if (value) prefs.proxyUrl = value; else delete prefs.proxyUrl;
  persistPrefs();
  const again = state.account?.rsn || state.pendingRsn || $("#rsn").value.trim();
  if (again) lookup(again); else renderAccount();
});

$("#lookup").addEventListener("submit", (ev) => {
  ev.preventDefault();
  lookup($("#rsn").value);
});

$("#theme").addEventListener("click", () => {
  const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", next);
  prefs.theme = next;
  persistPrefs();
});

/* Boot ----------------------------------------------------------------------------------------- */

async function loadJson(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path} returned HTTP ${res.status}`);
  return res.json();
}

async function boot() {
  renderAll();
  setInterval(tickTimers, 1000);
  try {
    const [catalog, gear, patches] = await Promise.all([
      loadJson("data/catalog.json"), loadJson("data/gear.json"), loadJson("data/patches.json"),
    ]);
    state.data = { catalog, gear, patches };
  } catch (err) {
    state.dataError = `Could not load the planner data (${err.message}). Reload the page; if this keeps happening the site may be mid-deploy.`;
  }
  renderAll();
  // Latest stats on every open: the shared link wins, then the most recent lookup.
  const first = params.get("rsn") || state.recent[0];
  if (first) {
    $("#rsn").value = first;
    lookup(first);
  }
}

boot();
