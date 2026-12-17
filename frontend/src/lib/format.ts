/** Money is integer millimes. Display: French style, 3 decimals, half-up already applied server-side. */
export function formatAmount(millimes: number | null | undefined): string {
  if (millimes === null || millimes === undefined) return "—";
  const sign = millimes < 0 ? "-" : "";
  const abs = Math.abs(Math.trunc(millimes));
  const units = Math.floor(abs / 1000);
  const frac = String(abs % 1000).padStart(3, "0");
  const grouped = String(units).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
  return `${sign}${grouped},${frac}`;
}

export function formatTND(millimes: number | null | undefined, currency = "TND"): string {
  if (millimes === null || millimes === undefined) return "—";
  return `${formatAmount(millimes)} ${currency}`;
}

/** Parse a user-entered TND amount ("24,5" / "24.500") into millimes without float errors. */
export function parseTND(input: string): number | null {
  const t = input.trim().replace(/[\s\u00a0\u202f]/g, "");
  if (!t || (t.includes(",") && t.includes("."))) return null;
  const m = t.replace(",", ".").match(/^(\d+)(?:\.(\d{0,3}))?$/);
  if (!m) return null;
  return Number(m[1]) * 1000 + Number((m[2] ?? "").padEnd(3, "0"));
}

/** "10" or "12,5" → basis points (1000, 1250); null when invalid or out of 0.01–90 %. */
export function parsePercent(input: string): number | null {
  const m = input.trim().replace(",", ".").match(/^(\d{1,2})(?:\.(\d{1,2}))?$/);
  if (!m) return null;
  const bp = Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0"));
  return bp >= 1 && bp <= 9000 ? bp : null;
}

const TZ = "Africa/Tunis";

export function formatDateTime(iso: string | null | undefined, lang: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-TN-u-nu-latn" : "fr-TN", {
    timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

export function formatDate(iso: string | null | undefined, lang: string): string {
  if (!iso) return "—";
  const d = iso.length === 10 ? new Date(`${iso}T12:00:00Z`) : new Date(iso);
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-TN-u-nu-latn" : "fr-TN", { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric" }).format(d);
}

export function todayLocal(): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  return parts;
}

/** Remaining time until a deadline, as {hours, minutes, overdue, label}. */
export function timeLeft(iso: string, now = Date.now()) {
  const ms = new Date(iso).getTime() - now;
  const overdue = ms <= 0;
  const abs = Math.abs(ms);
  const hours = Math.floor(abs / 3_600_000);
  const minutes = Math.floor((abs % 3_600_000) / 60_000);
  return { overdue, hours, minutes, label: `${hours} h ${String(minutes).padStart(2, "0")}` };
}

export function productName(p: { name_fr: string; name_ar?: string | null }, lang: string): string {
  return lang === "ar" && p.name_ar ? p.name_ar : p.name_fr;
}
