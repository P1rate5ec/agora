// Staff side of the waitlist (services/agora/modules/waitlist/router.py, /waitlist/admin/*). Human admins only; every
// call, the counts included, is written to the staff audit trail with the reason given.
import { http } from "./http";

/** Whether confirmation e-mails go out, against which limits (waitlist/sending.py). */
export interface WaitlistSendingState {
  state: "normal" | "slowed" | "paused" | "full";
  reason: "held_by_staff" | "refusals" | "daily_budget" | "hourly_budget" | "relay_trouble" | "long_queue" | null;
  until: string | null; queued: number; queue_limit: number; oldest_queued_at: string | null;
  sent_today: number; daily_budget: number; sent_this_hour: number; hourly_budget: number; refused_today: number; refusals_limit: number;
}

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
    limits?: WaitlistSendingState;
  };
}
export interface WaitlistExportRow {
  email: string; field: string; field_other: string | null; lang: string; consent_version: string; consent_text: string;
  consented_at: string; confirmed_at: string | null; unsubscribe_url: string;
}

export const waitlistAdmin = {
  summary: () => http.get<WaitlistSummary>("/waitlist/admin/summary"),
  exportConfirmed: async (reason: string) => (await http.post<{ items: WaitlistExportRow[] }>("/waitlist/admin/export", { reason })).items,
  setHeld: (held: boolean, reason: string) => http.post<WaitlistSendingState>("/waitlist/admin/sending", { held, reason }),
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
