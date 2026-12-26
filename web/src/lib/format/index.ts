/**
 * The one date formatter (design rule S15). Every date a member sees goes through here:
 *   under a minute "now", under an hour "12m", under a day "3h", under 7 days "6d";
 *   within the current year "Dec 5" (fr: "5 déc."), otherwise "Dec 5, 2025" (fr: "5 déc. 2025").
 * Future dates (deadlines, expiry) skip the relative form and show the calendar date.
 * The absolute date and time ("Dec 5, 2026, 3:04 PM") belongs in the element's title / aria (see <When/>).
 * No ISO dates, no week numbers. Locale: the interface language (en / fr), never the raw browser locale.
 */
import { currentLang, type Lang } from "@/lib/i18n/lang";

const LOCALE: Record<Lang, string> = { en: "en-US", fr: "fr-CA" };
const NOW_WORD: Record<Lang, string> = { en: "now", fr: "à l’instant" };
const UNIT: Record<Lang, { m: string; h: string; d: string }> = { en: { m: "m", h: "h", d: "d" }, fr: { m: " min", h: " h", d: " j" } };

export interface FormatOptions { lang?: Lang; now?: number }

const toDate = (v: string | number | Date): Date => (v instanceof Date ? v : new Date(v));
const valid = (d: Date) => !Number.isNaN(d.getTime());

/** Calendar date: "Dec 5" in the current year, else "Dec 5, 2025". */
export function formatDay(v: string | number | Date, o: FormatOptions = {}): string {
  const d = toDate(v);
  if (!valid(d)) return "";
  const lang = o.lang ?? currentLang();
  const now = new Date(o.now ?? Date.now());
  const sameYear = d.getFullYear() === now.getFullYear();
  return d.toLocaleDateString(LOCALE[lang], { month: "short", day: "numeric", ...(sameYear ? {} : { year: "numeric" }) });
}

/** Short date for lists: relative under 7 days ("now", "12m", "3h", "6d"), then formatDay. */
export function formatDate(v: string | number | Date, o: FormatOptions = {}): string {
  const d = toDate(v);
  if (!valid(d)) return "";
  const lang = o.lang ?? currentLang();
  const now = o.now ?? Date.now();
  const s = Math.round((now - d.getTime()) / 1000);
  if (s < -60) return formatDay(d, { lang, now });
  const u = UNIT[lang];
  if (s < 60) return NOW_WORD[lang];
  if (s < 3600) return `${Math.floor(s / 60)}${u.m}`;
  if (s < 86400) return `${Math.floor(s / 3600)}${u.h}`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}${u.d}`;
  return formatDay(d, { lang, now });
}

/** Full absolute date and time, for title attributes and screen readers. */
export function formatAbsolute(v: string | number | Date, o: Pick<FormatOptions, "lang"> = {}): string {
  const d = toDate(v);
  if (!valid(d)) return "";
  const lang = o.lang ?? currentLang();
  return d.toLocaleString(LOCALE[lang], { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

/** Time of day only ("3:04 PM" / "15 h 04"), e.g. "Last checked 3:04 PM". */
export function formatClock(v: string | number | Date, o: Pick<FormatOptions, "lang"> = {}): string {
  const d = toDate(v);
  if (!valid(d)) return "";
  const lang = o.lang ?? currentLang();
  return d.toLocaleTimeString(LOCALE[lang], { hour: "numeric", minute: "2-digit" });
}

/** A whole number in the interface language ("1,234" / "1 234"). */
export function formatNumber(n: number, o: Pick<FormatOptions, "lang"> = {}): string {
  return n.toLocaleString(LOCALE[o.lang ?? currentLang()]);
}

/** "HH:MM" (24h, as forms store it) shown in the interface language: "10:00 PM" / "22 h 00". */
export function formatHm(hm: string, o: Pick<FormatOptions, "lang"> = {}): string {
  const m = /^(\d{1,2}):(\d{2})/.exec(hm);
  if (!m) return hm;
  const d = new Date(2000, 0, 1, Number(m[1]), Number(m[2]));
  return formatClock(d, o);
}

/** "NL" as "Netherlands". Anything that is not a country code comes back as it is. */
export function countryName(code: string | null | undefined): string {
  try {
    return code && /^[A-Z]{2}$/.test(code) ? new Intl.DisplayNames([LOCALE[currentLang()]], { type: "region" }).of(code) ?? code : code ?? "";
  } catch { return code ?? ""; }
}

/** A month as the API sends it ("2026-11"): "November 2026", or "Nov 2026" with `short`. */
export function formatMonth(ym: string, o: Pick<FormatOptions, "lang"> & { short?: boolean } = {}): string {
  const m = /^(\d{4})-(\d{2})/.exec(ym);
  if (!m) return ym;
  return new Date(Number(m[1]), Number(m[2]) - 1, 1).toLocaleDateString(LOCALE[o.lang ?? currentLang()], { month: o.short ? "short" : "long", year: "numeric" });
}
