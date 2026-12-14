// Gear ladders: per combat style and slot, best first. Usability is decided by skill levels only;
// quests and diaries appear as notes on the item.

export const GEAR_STYLES = ["melee", "ranged", "magic"];
export const SLOT_ORDER = ["weapon", "shield", "head", "cape", "neck", "ammo", "body", "legs", "hands", "feet", "ring"];

export function itemUrl(wikiBase, name) {
  return wikiBase + encodeURIComponent(name.replace(/ /g, "_")).replace(/%28/g, "(").replace(/%29/g, ")").replace(/%27/g, "'");
}

export function reqLabel(reqs) {
  if (!reqs || !reqs.length) return "No skill requirement";
  return reqs.map((r) => `${r.skill} ${r.level}`).join(", ");
}

export function evaluateItem(item, account) {
  const reqs = item.reqs ?? [];
  const checks = reqs.map((r) => {
    const have = account ? account.skills?.[r.skill]?.level ?? 1 : null;
    return { skill: r.skill, level: r.level, have, ok: have == null ? null : have >= r.level };
  });
  const missing = checks.filter((c) => c.ok === false);
  const state = !account ? "unknown" : missing.length ? "locked" : "usable";
  return { ...item, checks, missing, state };
}

/** Returns [{ slot, items:[evaluated], bestIndex }] for a style, in display order. */
export function evaluateStyle(gear, style, account) {
  const slots = gear?.styles?.[style]?.slots ?? {};
  return SLOT_ORDER.filter((slot) => Array.isArray(slots[slot]) && slots[slot].length).map((slot) => {
    const items = slots[slot].map((item) => evaluateItem(item, account));
    return { slot, items, bestIndex: items.findIndex((i) => i.state === "usable") };
  });
}

/** Search narrows the list; "usable only" dims (or, in hide mode, removes) locked items. */
export function filterStyle(slots, { query = "", usableOnly = false, mode = "dim" } = {}) {
  const tokens = String(query).toLowerCase().split(/\s+/).filter(Boolean);
  const out = [];
  for (const group of slots) {
    let items = group.items.filter((i) => {
      if (!tokens.length) return true;
      const hay = `${i.name} ${group.slot} ${(i.notes ?? []).join(" ")} ${reqLabel(i.reqs)}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
    items = items.map((i) => ({ ...i, dim: usableOnly && i.state === "locked" }));
    if (mode === "hide") items = items.filter((i) => !i.dim);
    if (items.length) out.push({ ...group, items, bestIndex: items.findIndex((i) => i.state === "usable") });
  }
  return out;
}

/**
 * One row per slot for the best-in-slot table: the overall best item, the best one the account can use,
 * and the closest upgrade above it (the locked item needing the fewest extra levels, ties to the better one).
 */
export function loadout(slots) {
  return slots.map((g) => {
    const best = g.bestIndex >= 0 ? g.items[g.bestIndex] : null;
    const above = g.items.slice(0, g.bestIndex >= 0 ? g.bestIndex : g.items.length).filter((i) => i.state === "locked");
    const gap = (i) => i.missing.reduce((sum, m) => sum + (m.level - m.have), 0);
    const next = above.reduce((pick, i) => (pick == null || gap(i) < gap(pick) ? i : pick), null);
    return {
      slot: g.slot,
      top: g.items[0] ?? null,
      best,
      next,
      nextGap: next ? gap(next) : 0,
      isBis: Boolean(best && best === g.items[0]),
    };
  });
}
