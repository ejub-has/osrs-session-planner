// Farm run and birdhouse timers. Pure maths plus a small persistence class.
import { load, save, KEYS } from "./store.js";

export function cropMinutes(crop) {
  return crop.stage_minutes * crop.stages;
}

export function readyAt(timer) {
  return timer.startedAt + timer.minutes * 60000;
}

export function remainingMs(timer, now) {
  return Math.max(0, readyAt(timer) - now);
}

export function isReady(timer, now) {
  return now >= readyAt(timer);
}

export function formatDuration(ms) {
  const total = Math.ceil(ms / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

export function formatMinutes(minutes) {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (!h) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}

/** Flat list of { patch, crop, minutes, label } for the farm run picker. */
export function cropOptions(patches) {
  const out = [];
  for (const patch of patches?.patches ?? []) {
    for (const crop of patch.crops) {
      out.push({
        patchId: patch.id,
        patch: patch.name,
        crop: crop.name,
        minutes: cropMinutes(crop),
        computed: Boolean(crop.computed),
        label: `${patch.name}: ${crop.name}`,
      });
    }
  }
  return out;
}

export class TimerStore {
  constructor(storage, { now = () => Date.now(), idFn } = {}) {
    this.storage = storage;
    this.now = now;
    this.idFn = idFn ?? (() => `${now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`);
    const stored = load(storage, KEYS.timers, []);
    this.timers = Array.isArray(stored) ? stored.filter(TimerStore.isValid) : [];
  }

  static isValid(t) {
    return t && typeof t.id === "string" && typeof t.label === "string"
      && Number.isFinite(t.startedAt) && Number.isFinite(t.minutes) && t.minutes > 0;
  }

  list() {
    return [...this.timers].sort((a, b) => readyAt(a) - readyAt(b));
  }

  add({ kind, label, minutes, startedAt, note = "" }) {
    const timer = {
      id: this.idFn(),
      kind,
      label,
      minutes,
      startedAt: startedAt ?? this.now(),
      note,
    };
    this.timers.push(timer);
    this.persist();
    return timer;
  }

  remove(id) {
    this.timers = this.timers.filter((t) => t.id !== id);
    this.persist();
  }

  clearReady() {
    const now = this.now();
    this.timers = this.timers.filter((t) => !isReady(t, now));
    this.persist();
  }

  persist() {
    save(this.storage, KEYS.timers, this.timers);
  }
}
