// Plain-language labels and dates shared by the Many Hands screens.
import type { StudyStatus } from "./api";

export const STATUS_LABEL: Record<StudyStatus, string> = {
  draft: "Draft", recruiting: "Open to labs", closed: "Sign-ups closed", released: "Results released", cancelled: "Cancelled",
};
export const ETHICS_LABEL = { pending: "Not confirmed yet", approved: "Approved or exempt", not_required: "Not needed" } as const;
export const LAB_LABEL = { accepted: "Signed, no data yet", submitted: "Data sealed", dropped: "Withdrew", missed: "Did not return data" } as const;

export const endOfDay = (day: string) => `${day}T23:59:00Z`;

export function day(iso: string | null | undefined): string {
  if (!iso) return "no date yet";
  return new Intl.DateTimeFormat("en-US", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(iso));
}

export function timeLeft(iso: string | null, now = Date.now()): string {
  if (!iso) return "";
  const ms = Date.parse(iso) - now;
  if (ms <= 0) return "passed";
  const days = Math.floor(ms / 86_400_000);
  return days >= 1 ? `${days} day${days === 1 ? "" : "s"} left` : "less than a day left";
}

export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");
