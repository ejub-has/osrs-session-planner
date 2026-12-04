// Evaluates a method's requirements against an account.
//
// Qualification is decided by required skills only. Quests, diaries, items and free-text
// requirements are carried alongside as notes (quests can be ticked off per account in the UI).

export function evaluateRequirements(requirements, account, questMarks = {}) {
  const r = requirements ?? {};
  const skills = (r.skills ?? []).map((s) => {
    const have = account ? account.skills?.[s.skill]?.level ?? 1 : null;
    const kind = s.kind === "recommended" ? "recommended" : "required";
    return {
      skill: s.skill,
      level: s.level,
      note: s.note ?? "",
      kind,
      have,
      ok: have == null ? null : have >= s.level,
      deficit: have == null ? null : Math.max(0, s.level - have),
    };
  });
  const unmet = skills.filter((s) => s.kind === "required" && s.ok === false);
  const mark = (name) => (questMarks[name] === true ? "done" : questMarks[name] === false ? "todo" : "unknown");
  return {
    skills,
    unmet,
    qualified: account ? unmet.length === 0 : null,
    maxDeficit: unmet.reduce((m, s) => Math.max(m, s.deficit), 0),
    quests: (r.quests ?? []).map((name) => ({ name, status: mark(name) })),
    diaries: (r.diaries ?? []).map((name) => ({ name, status: mark(name) })),
    items: r.items ?? [],
    other: r.other ?? [],
  };
}

export function skillLabel(s) {
  return `${s.skill} ${s.level}`;
}

/** "Needs Fishing 72 (you 68)" or "Needs Ranged 90 (you 85) and 1 more". */
export function deficitLabel(unmet) {
  if (!unmet.length) return "";
  const worst = [...unmet].sort((a, b) => b.deficit - a.deficit)[0];
  const head = `Needs ${worst.skill} ${worst.level} (you ${worst.have})`;
  return unmet.length > 1 ? `${head} and ${unmet.length - 1} more` : head;
}
