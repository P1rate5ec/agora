// Matches services/agora/modules/moderation/router.py.
import { http } from "./http";

export type ReportTarget = "user" | "chat_message" | "feed_status" | "profile" | "group" | "agent" | "question" | "question_post" | "other";
export const REPORT_REASONS = ["spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other"] as const;
export type ReportReason = (typeof REPORT_REASONS)[number];
export type ResolveAction = "dismiss" | "warn" | "remove_content" | "suspend" | "ban";

export interface Report {
  id: string;
  kind: ReportTarget;
  target_id: string;
  reason: ReportReason;
  status: string;
  created_at: string;
  resolution?: string | null;
  reporter_id?: string;
  details?: string;
  target_user_id?: string | null;
  // Third-pass audit N11: what the reporter named (unverified, never acted on), who set the target, two-person bans.
  claimed_user_id?: string | null;
  target_set_by?: string | null;
  proposed_action?: string | null;
  proposed_by?: string | null;
  assigned_to?: string | null;
  source?: string;
}

/** An appeal a member filed against a moderator action (staff view). */
export interface StaffAppeal { id: string; action_id: string; user_id: string; text: string; status: "open" | "upheld" | "overturned"; decision_note: string }
export interface ModAuditRow { id: string; actor_id: string; action: string; subject_type: string; subject_id: string; detail?: unknown; created_at: string }
export interface UnbanResult { user_id: string; status: "awaiting_second" | "active"; report_id: string }

export const moderation = {
  block: (userId: string) => http.post<{ blocked_id: string }>(`/moderation/blocks/${encodeURIComponent(userId)}`),
  unblock: (userId: string) => http.del<{ removed: boolean }>(`/moderation/blocks/${encodeURIComponent(userId)}`),
  blocks: async () => (await http.get<{ blocked_id: string }[]>("/moderation/blocks")).map((b) => b.blocked_id),
  report: (r: { kind: ReportTarget; target_id: string; reason: ReportReason; details?: string; target_user_id?: string }) =>
    http.post<Report>("/moderation/reports", r),
  // ---- staff: assign, appeals, the moderation log, lifting a ban (each call is written to the staff audit trail)
  assign: (id: string) => http.post<Report & { assigned_to?: string | null }>(`/moderation/queue/${encodeURIComponent(id)}/assign`),
  appeals: () => http.get<StaffAppeal[]>("/moderation/appeals"),
  /** A different moderator than the one who acted must decide (the API answers 403 otherwise). */
  decideAppeal: (id: string, overturn: boolean, note = "") =>
    http.post<StaffAppeal>(`/moderation/appeals/${encodeURIComponent(id)}/decide`, { overturn, note }),
  audit: (limit = 50, offset = 0) => http.get<ModAuditRow[]>("/moderation/audit", { limit, offset }),
  /** Two staff members: the first call proposes ("awaiting_second"), a different one lifts the ban ("active"). */
  unban: (userId: string) => http.post<UnbanResult>(`/moderation/users/${encodeURIComponent(userId)}/unban`),
  /** `contact_email` is "" when the operator set none: send people to the contact page then. */
  policy: () => http.get<{ minimum_age: number; summary: string[]; contact_email: string; contact_page?: string }>("/moderation/policy"),
  queue: (status = "open") => http.get<Report[]>("/moderation/queue", { status }),
  // targetUserId: only for reports the server could not bind (chat message, group, other); the moderator names the author.
  // withoutCopy: remove content even though the evidence copy could not be made (the API answered 409 first).
  // suspend/ban return status "awaiting_second" until a second moderator (or an admin) confirms.
  resolve: (id: string, action: ResolveAction, note = "", targetUserId?: string, withoutCopy = false) =>
    http.post<Report>(`/moderation/queue/${encodeURIComponent(id)}/resolve`,
      { action, note, ...(targetUserId ? { target_user_id: targetUserId } : {}), ...(withoutCopy ? { without_copy: true } : {}) }),
};
