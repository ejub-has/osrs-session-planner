// View-model logic for the XP and GP tabs: rates, classification, filtering, sorting.
import { evaluateRequirements, deficitLabel } from "./requirements.js";
import { xpForLevel } from "./levels.js";

export const DEFAULT_FILTERS = {
  qualifiedOnly: true,
  windowOn: false,
  windowLevels: 10,
  minRate: 0,
  skill: "",
  category: "",
  targetLevel: 0,
};

/** The skill and level that best describe where a method sits on the level curve. */
export function primarySkill(entry) {
  if (entry.type === "xp") {
    return entry.skill ? { skill: entry.skill, level: entry.min_level ?? 1 } : null;
  }
  const skills = entry.requirements?.skills ?? [];
  const required = skills.filter((s) => s.kind !== "recommended");
  const pool = required.length ? required : skills;
  if (!pool.length) return null;
  return pool.reduce((best, s) => (s.level > best.level ? s : best), pool[0]);
}

/** XP/hr at the account's level (or the best listed rate without an account); GP/hr for GP entries. */
export function effectiveRate(entry, account) {
  if (entry.type === "gp") return entry.gp_hr ?? null;
  const rows = entry.xp_hr_by_level;
  if (Array.isArray(rows) && rows.length) {
    if (!account) return Math.max(...rows.map((r) => r[1]));
    const have = account.skills?.[entry.skill]?.level ?? 1;
    const reached = rows.filter((r) => r[0] <= have);
    return (reached.length ? reached[reached.length - 1] : rows[0])[1];
  }
  return entry.xp_hr ?? null;
}

export function searchHaystack(entry) {
  const r = entry.requirements ?? {};
  return [
    entry.name, entry.skill, entry.category, entry.subcategory, entry.intensity, entry.notes, entry.assumption,
    ...(r.skills ?? []).map((s) => `${s.skill} ${s.level}`),
    ...(r.quests ?? []), ...(r.diaries ?? []), ...(r.items ?? []), ...(r.other ?? []),
  ].filter(Boolean).join(" ").toLowerCase();
}

export function matchesQuery(entry, query) {
  const tokens = String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!tokens.length) return true;
  const hay = searchHaystack(entry);
  return tokens.every((t) => hay.includes(t));
}

/**
 * Classifies one entry.
 * status: unknown (no account) | qualified | locked | past (the method's level range ended below you)
 * reasons: why the entry falls outside the active filters (empty means it matches)
 */
export function classifyEntry(entry, ctx) {
  const { account, quests = {}, filters = DEFAULT_FILTERS } = ctx;
  const evaluation = evaluateRequirements(entry.requirements, account, quests);
  const prim = primarySkill(entry);
  const have = account && prim ? account.skills?.[prim.skill]?.level ?? 1 : null;
  const rate = effectiveRate(entry, account);

  let status = "unknown";
  if (account) status = evaluation.qualified ? "qualified" : "locked";
  const past = account && entry.type === "xp" && entry.max_level != null && have > entry.max_level;
  if (past && status === "qualified") status = "past";

  const reasons = [];
  if (filters.qualifiedOnly && status === "locked") {
    reasons.push({ code: "locked", label: deficitLabel(evaluation.unmet) });
  }
  if (filters.windowOn && account && prim) {
    const gap = have - prim.level;
    if (past) {
      reasons.push({ code: "window", label: `Range ended at ${entry.max_level}; you are ${have}` });
    } else if (gap > filters.windowLevels) {
      reasons.push({ code: "window", label: `${prim.skill} ${prim.level} is ${gap} levels below you` });
    }
  }
  if (filters.minRate > 0 && (rate == null || rate < filters.minRate)) {
    reasons.push({ code: "rate", label: rate == null ? "No rate listed" : "Below minimum rate" });
  }
  if (filters.skill && entry.skill !== filters.skill) {
    reasons.push({ code: "skill", label: `Not ${filters.skill}` });
  }
  if (filters.category && entry.category !== filters.category) {
    reasons.push({ code: "category", label: `Not ${filters.category}` });
  }

  return { status, evaluation, rate, reasons, dim: reasons.length > 0 };
}

/** Sortable columns. Each returns a number or string; null always sorts last whatever the direction. */
export const SORT_KEYS = {
  rate: (r) => r.rate,
  gp: (r) => r.entry.gp_hr,
  level: (r) => r.entry.type === "xp" ? r.entry.min_level : (primarySkill(r.entry)?.level ?? null),
  name: (r) => r.entry.name.toLowerCase(),
  category: (r) => [r.entry.category, r.entry.subcategory].filter(Boolean).join(" / ").toLowerCase() || null,
  intensity: (r) => ({ low: 1, moderate: 2, medium: 2, high: 3 })[String(r.entry.intensity ?? "").toLowerCase()] ?? null,
};

export const DEFAULT_SORT = { key: "rate", dir: "desc" };

export function compareRows(a, b, sort = DEFAULT_SORT, extra = {}) {
  const get = extra[sort.key] ?? SORT_KEYS[sort.key] ?? SORT_KEYS.rate;
  const va = get(a);
  const vb = get(b);
  if (va == null || vb == null) {
    if (va == null && vb != null) return 1;
    if (vb == null && va != null) return -1;
  } else if (va !== vb) {
    const c = typeof va === "string" ? va.localeCompare(vb) : va - vb;
    return sort.dir === "asc" ? c : -c;
  }
  if (sort.key !== "rate" && (a.rate ?? -1) !== (b.rate ?? -1)) return (b.rate ?? -1) - (a.rate ?? -1);
  return a.entry.name.localeCompare(b.entry.name);
}

/**
 * Returns rows ready to render. Search always narrows the list; filters either dim
 * (mode "dim", default) or remove (mode "hide") the entries that fall outside them.
 * Rows inside the filters come first; within each group rows follow ctx.sort (default: rate, high first).
 * ctx.sortExtra can add sort keys that need view state (time to level).
 */
export function buildRows(entries, ctx) {
  const rows = entries
    .filter((e) => matchesQuery(e, ctx.query))
    .map((entry) => ({ entry, ...classifyEntry(entry, ctx) }));
  const visible = ctx.mode === "hide" ? rows.filter((r) => !r.dim) : rows;
  return visible.sort((a, b) => {
    if (a.dim !== b.dim) return a.dim ? 1 : -1;
    return compareRows(a, b, ctx.sort ?? DEFAULT_SORT, ctx.sortExtra);
  });
}

/**
 * Hours of a method needed to reach `target` (default: the next level) from the account's current XP.
 * Returns null without an account or rate, and 0 when the target is already reached. The rate is held
 * constant, so for methods whose rate rises with level the estimate is conservative.
 */
export function hoursToLevel(entry, account, rate, target) {
  if (!account || entry.type !== "xp" || !entry.skill || !(rate > 0)) return null;
  const skill = account.skills?.[entry.skill];
  if (!skill) return null;
  const goal = Math.min(99, Math.max(2, Math.floor(target || skill.level + 1)));
  const need = xpForLevel(goal) - (skill.xp ?? xpForLevel(skill.level));
  return need <= 0 ? 0 : need / rate;
}

/** "45 min", "3.2 h", "41 h", "—" */
export function formatHours(h) {
  if (h == null || !Number.isFinite(h)) return "—";
  if (h === 0) return "done";
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  return h < 10 ? `${h.toFixed(1)} h` : `${Math.round(h).toLocaleString("en-US")} h`;
}
