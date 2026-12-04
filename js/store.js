// Small wrapper over localStorage that never throws and falls back to memory.

export function memoryStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => { m.set(k, String(v)); },
    removeItem: (k) => { m.delete(k); },
  };
}

export function browserStorage() {
  try {
    if (typeof window === "undefined" || !window.localStorage) return memoryStorage();
    const probe = "__osrs_probe__";
    window.localStorage.setItem(probe, "1");
    window.localStorage.removeItem(probe);
    return window.localStorage;
  } catch {
    return memoryStorage();
  }
}

export function load(storage, key, fallback) {
  try {
    const raw = storage.getItem(key);
    return raw == null ? fallback : JSON.parse(raw);
  } catch {
    return fallback;
  }
}

export function save(storage, key, value) {
  try {
    storage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export const KEYS = {
  recent: "osrs.recent.v1",
  filters: "osrs.filters.v1",
  prefs: "osrs.prefs.v1",
  timers: "osrs.timers.v1",
  quests: "osrs.quests.v1",
};
