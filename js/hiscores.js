// Hiscores lookup and parsing (regular accounts only).
import { SKILLS, levelForXp, combatLevel, normalizeSkillName } from "./levels.js";

export class LookupError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "LookupError";
    this.code = code;
  }
}

// Row order of the CSV ("index_lite.ws") form. The skill list ends with Sailing; if the
// service orders rows differently the JSON form (which names each skill) is used instead.
const CSV_ORDER = ["Overall", ...SKILLS];

export function normalizeRsn(input) {
  const raw = String(input ?? "").replace(/[ _]+/g, " ").replace(/\s+/g, " ").trim();
  if (!raw) return { ok: false, error: "Enter a player name." };
  if (raw.length > 12) return { ok: false, error: "Player names are 12 characters or fewer." };
  if (!/^[A-Za-z0-9 -]+$/.test(raw)) {
    return { ok: false, error: "Names can contain letters, numbers, spaces and hyphens only." };
  }
  return { ok: true, rsn: raw };
}

function emptySkill(name) {
  return name === "Hitpoints"
    ? { level: 10, xp: 1154, rank: -1 }
    : { level: 1, xp: 0, rank: -1 };
}

function finishSkill(name, row) {
  const xp = Math.max(0, Number(row.xp ?? 0) || 0);
  const given = Number(row.level ?? 0) || 0;
  const floor = name === "Hitpoints" ? 10 : 1;
  const level = Math.max(floor, given > 0 ? given : levelForXp(xp));
  return { level, xp, rank: Number(row.rank ?? -1) };
}

function rowsFromCsv(text) {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const rows = [];
  for (let i = 0; i < Math.min(lines.length, CSV_ORDER.length); i += 1) {
    const [rank, level, xp] = lines[i].split(",").map((n) => Number(n));
    if ([rank, level, xp].some((n) => Number.isNaN(n))) {
      throw new LookupError("parse", "The hiscores response was not in the expected format.");
    }
    rows.push({ name: CSV_ORDER[i], rank, level, xp });
  }
  return rows;
}

/** Accepts the JSON form ({ skills: [{ name, level, xp, rank }] }) or the CSV form. */
export function parseHiscores(payload, rsn = "") {
  let rows;
  if (typeof payload === "string") {
    const trimmed = payload.trim();
    if (trimmed.startsWith("{")) return parseHiscores(JSON.parse(trimmed), rsn);
    if (!trimmed || trimmed.startsWith("<")) {
      throw new LookupError("parse", "The hiscores response was not in the expected format.");
    }
    rows = rowsFromCsv(trimmed);
  } else if (payload && Array.isArray(payload.skills)) {
    rows = payload.skills;
  } else {
    throw new LookupError("parse", "The hiscores response was not in the expected format.");
  }

  const skills = Object.fromEntries(SKILLS.map((s) => [s, emptySkill(s)]));
  let overall = null;
  const seen = new Set();
  for (const row of rows) {
    const label = String(row.name ?? "").trim();
    if (label.toLowerCase() === "overall") {
      overall = finishSkill("Overall", row);
      continue;
    }
    const name = normalizeSkillName(label);
    if (!name) continue;
    skills[name] = finishSkill(name, row);
    seen.add(name);
  }

  const totalFromSkills = SKILLS.reduce((sum, s) => sum + skills[s].level, 0);
  const levels = Object.fromEntries(SKILLS.map((s) => [s, skills[s].level]));
  return {
    rsn,
    skills,
    overall: overall ?? { level: totalFromSkills, xp: SKILLS.reduce((a, s) => a + skills[s].xp, 0), rank: -1 },
    combat: combatLevel(levels),
    missingSkills: SKILLS.filter((s) => !seen.has(s)),
  };
}

export function directUrl(base, rsn) {
  return `${base}?player=${encodeURIComponent(rsn)}`;
}

export function proxyRequestUrl(proxy, rsn) {
  return `${proxy}${proxy.includes("?") ? "&" : "?"}player=${encodeURIComponent(rsn)}`;
}

async function timedFetch(fetchImpl, url, timeoutMs) {
  const controller = typeof AbortController === "undefined" ? null : new AbortController();
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    return await fetchImpl(url, controller ? { signal: controller.signal } : undefined);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

/**
 * Looks a player up. With a proxy configured it is asked first (the official hiscores send no CORS header,
 * so a direct browser request normally fails and only adds a console error and a delay); the direct URL is
 * the fallback, so the app keeps working if the hiscores ever allow cross-origin reads or the proxy is down.
 * Throws LookupError with code: invalid-name | not-found | rate-limited | blocked | parse | upstream.
 */
export async function fetchHiscores(input, options = {}) {
  const {
    fetchImpl = globalThis.fetch,
    directBase,
    proxyUrl = "",
    timeoutMs = 12000,
    now = () => Date.now(),
  } = options;

  const v = normalizeRsn(input);
  if (!v.ok) throw new LookupError("invalid-name", v.error);

  const direct = { via: "direct", url: directUrl(directBase, v.rsn) };
  const attempts = proxyUrl ? [{ via: "proxy", url: proxyRequestUrl(proxyUrl, v.rsn) }, direct] : [direct];

  let last = null;
  for (const attempt of attempts) {
    try {
      const res = await timedFetch(fetchImpl, attempt.url, timeoutMs);
      if (res.status === 404) {
        throw new LookupError("not-found", `No hiscores entry for "${v.rsn}". Check the spelling; accounts with no ranked skills do not appear.`);
      }
      if (res.status === 429) {
        throw new LookupError("rate-limited", "The hiscores service is rate limiting requests. Wait a minute and try again.");
      }
      if (!res.ok) throw new LookupError("upstream", `The hiscores service returned HTTP ${res.status}.`);
      const account = parseHiscores(await res.text(), v.rsn);
      account.fetchedAt = now();
      account.via = attempt.via;
      return account;
    } catch (err) {
      if (err instanceof LookupError && (err.code === "not-found" || err.code === "rate-limited")) throw err;
      last = err;
    }
  }

  if (last instanceof LookupError && last.code !== "upstream") throw last;
  if (last instanceof LookupError) throw last;
  throw new LookupError(
    "blocked",
    proxyUrl
      ? "Could not reach the hiscores directly or through the configured proxy."
      : "The hiscores cannot be read from a browser without a proxy, and none is configured. Set one under Connection below, or see the README section on hiscores access.",
  );
}
