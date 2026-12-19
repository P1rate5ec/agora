// Staff side of the waitlist (services/agora/modules/waitlist/router.py, /waitlist/admin/*). Human admins only; every
// call, the counts included, is written to the staff audit trail with the reason given.
import { http } from "./http";

export interface WaitlistSummary {
  open: boolean;
  open_setting: boolean;
  /** Why the waitlist is closed although it is switched on (missing sender details and the like). */
  problems: string[];
  email: "real" | "fake";
  confirmed: number;
  confirmed_by_field: Record<string, number>;
  pending: number;
  join_requests: number;
  removed: Record<string, number>;
  sending: {
    deferred_total: number; consecutive_deferrals: number; maybe_sent_deleted: number; refused_deleted: number;
    in_flight: number; last_failure_at: string | null; next_attempt_at: string | null;
  };
}
export interface WaitlistExportRow {
  email: string; field: string; field_other: string | null; lang: string; consent_version: string; consent_text: string;
  consented_at: string; confirmed_at: string | null; unsubscribe_url: string;
}

export const waitlistAdmin = {
  summary: () => http.get<WaitlistSummary>("/waitlist/admin/summary"),
  exportConfirmed: async (reason: string) => (await http.post<{ items: WaitlistExportRow[] }>("/waitlist/admin/export", { reason })).items,
  erase: (email: string, reason: string) => http.post<{ removed: boolean }>("/waitlist/admin/erase", { email, reason }),
};

const COLUMNS: (keyof WaitlistExportRow)[] = ["email", "field", "field_other", "lang", "consent_version", "consent_text", "consented_at", "confirmed_at", "unsubscribe_url"];

/** RFC 4180 CSV. A value that starts with = + - @ (or a tab/CR) gets a leading apostrophe so a spreadsheet never
 * runs it as a formula: `field_other` is free text typed by a stranger. */
export function waitlistCsv(rows: WaitlistExportRow[]): string {
  const cell = (v: unknown) => {
    let s = v === null || v === undefined ? "" : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [COLUMNS.join(","), ...rows.map((r) => COLUMNS.map((c) => cell(r[c])).join(","))].join("\r\n") + "\r\n";
}
