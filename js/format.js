// Number and time formatting shared by the UI and CSV export.

const trim = (s) => s.replace(/\.0+$|(\.\d*?)0+$/, "$1");

/** 3561172 -> "3.56M", 35800 -> "35.8k", 950 -> "950". Missing values render as an em dash. */
export function compact(n) {
  if (n == null || Number.isNaN(n)) return "—";
  const a = Math.abs(n);
  if (a >= 1_000_000) return `${trim((n / 1_000_000).toFixed(a >= 10_000_000 ? 1 : 2))}M`;
  if (a >= 10_000) return `${trim((n / 1_000).toFixed(a >= 100_000 ? 0 : 1))}k`;
  return Math.round(n).toLocaleString("en-US");
}

export function full(n) {
  return n == null || Number.isNaN(n) ? "—" : Math.round(n).toLocaleString("en-US");
}

export function clock(ms, locale) {
  return new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit" }).format(new Date(ms));
}

export function dateOnly(iso, locale) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "unknown date";
  return new Intl.DateTimeFormat(locale, { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" }).format(d);
}
