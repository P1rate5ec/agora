// The staff "Launch" page (services/agora/modules/staffaudit/launch_routes.py): anonymous totals and service health.
import { ApiError, authedFetch, http, isMock } from "./http";

/** A number of people, always as a range of five: `low` 0 is "fewer than 5". The server never sends an exact one. */
export interface People { low: number; text: string }
export type StepKey = "confirmed" | "invited" | "joined" | "onboarded" | "suggestion" | "sent" | "accepted" | "posted" | "week1" | "week2";
export interface LaunchStep { key: StepKey; label: string; people: People; /** Of how many people; only for coming back. */ of: People | null }
/** One day, or the week that starts on this Monday. A step that is null cannot be known yet. */
export interface LaunchPeriod { start: string; steps: Partial<Record<StepKey, People | null>> }
export interface LaunchFigures {
  last_day: string | null; counted_at: string | null; return_days: number; steps: LaunchStep[]; median_hours: number | null;
  days: LaunchPeriod[]; cohorts: LaunchPeriod[];
}
export type HealthKey = "setup_failed" | "mail_waiting" | "mail_failed" | "invites_undelivered" | "replies_failed" | "deliveries_dead" | "page_errors"
  | "reports" | "appeals" | "tickets" | "privacy" | "feedback";
export interface HealthItem { key: HealthKey; count: number; oldest_at: string | null }
export interface LaunchHealth { checked_at: string; mail_relay: "smtp" | "none" | "fake"; crash_days: number; items: HealthItem[] }
/** One queue on the staff "Today" screen (staffaudit/today.py). */
export interface TodayQueue { key: string; label: string; count: number; oldest_at: string | null; late: boolean; href: string }
export interface TodaySecond { kind: string; report_id: string | null; appeal_id: string | null; user_id: string | null; since: string; mine: boolean; expires_at: string | null }
export interface TodayView {
  checked_at: string; queues: TodayQueue[]; urgent: number; features: (Omit<TodayQueue, "key"> & { module: string })[]; second_person: TodaySecond[];
  staff: number; report_hours: number; safeguards: { freeze: boolean; evidence: boolean; pictures: boolean };
}

export const launch = {
  today: () => http.get<TodayView>("/staffaudit/today"),
  figures: () => http.get<LaunchFigures>("/staffaudit/launch"),
  health: () => http.get<LaunchHealth>("/staffaudit/launch/health"),
  /** The figures as a CSV file. The server writes each download to the staff log. */
  exportFile: async (): Promise<{ blob: Blob; filename: string }> => {
    if (isMock()) return { blob: new Blob([await http.post<string>("/staffaudit/launch/export")], { type: "text/csv" }), filename: "agora-launch.csv" };
    const res = await authedFetch("POST", "/staffaudit/launch/export");
    if (!res.ok) {
      const detail: unknown = await res.json().then((b) => b?.detail, () => undefined);
      throw new ApiError(res.status, typeof detail === "string" ? detail : "The file could not be made. Try again.", detail);
    }
    const name = /filename="([\w.-]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
    return { blob: await res.blob(), filename: name ?? "agora-launch.csv" };
  },
};
