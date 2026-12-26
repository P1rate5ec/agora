// Staff operations of the launch core: accounts that could not be set up, deletions that did not finish, side effects
// that gave up, safety settings, emergency switches and the staff log. Matches services/agora/modules/account/
// admin_routes.py, staffaudit/router.py, tripwire/router.py, bridge/router.py, reconcile/router.py, governance/router.py
// and questions/router.py. The server checks the role, refuses AI agents and writes the staff audit log.
import { http } from "./http";

const e = encodeURIComponent;

export interface ProvisioningRow { user_id: string; chat: string; feed: string; attempts: number; error: string; last_attempt_at: string | null }
export interface ProvisioningList { total: number; items: ProvisioningRow[] }
export interface ErasureStep { step: string; kind: string; status: string; attempts?: number; error?: string; outbox_status?: string; outbox_error?: string }
export interface StaffErasure {
  erasure_id: string; user_id: string; source: string; status: "in_progress" | "complete"; phase: "deleting" | "deleting_with_errors" | "complete";
  requested_at: string; completed_at: string | null; steps_total: number; steps_done: number; steps: ErasureStep[];
}
export interface EngineState { state: "in_sync" | "pending" | "dead" | "no_account"; attempts?: number; error?: string }
export interface EngineStatus { chat: EngineState; feed: EngineState; in_sync: boolean }
export interface AgeStatus { user_id: string }

export interface DeadItem { id: string; created_at: string | null; attempts: number; error: string }
export interface DeadItems { kind: string; replayable: boolean; items: DeadItem[] }
export interface SafetyChecks { since: string; scope: string; total: number; checks: { check: string; count: number; first_at: string; last_at: string }[] }
/** Is Agora's e-mail to members leaving the server? Counts, times and an error class; never an address or a text. */
export interface MailHealth {
  relay: "smtp" | "none" | "fake"; ok: boolean; retrying: number; oldest_retrying_at: string | null; failed_7d: number;
  last_error: string; last_error_at: string | null;
  /** Is a sender name and postal address set (shown under every notice and digest)? */
  sender_identity?: boolean;
  /** Addresses Agora stopped writing to (bounced, or reported as spam). */
  suppressed?: number;
}
export interface ChatSafety { status: "ok" | "open" | "unreachable" | "not_applicable"; ok: boolean; problems: string[]; warnings: string[]; applied: string[]; last_worker_state?: string | null }
export type SwitchName = "agents" | "execution" | "exports" | "payments" | "agent_grants" | "signups";
export interface KillSwitch { name: SwitchName; on: boolean; db_on: boolean; env_forced: boolean; reason: string; set_by: string; set_at: string | null }
export interface ReleaseState {
  commit_sha: string | null; env: string; mode: string; payments_activated: boolean; enabled: string[]; failed_modules: Record<string, string>;
  modules: { name: string; channel: string; running: boolean; reason: string }[]; known_blockers: unknown[]; problems: string[]; warnings: string[];
}

export interface StaffLogRow {
  id: string; at: string; staff_user_id: string; role: string; action: string; subject_user_ids: string[]; resource_type: string;
  resource_id: string; reason: string; break_glass_id: string | null;
}
export interface AccessRequest {
  id: string; requester_id: string; requester_role: string; action: string; subject_user_ids: string[]; resource_type: string;
  resource_id: string; reason: string; status: string; approver_id: string | null; expires_at: string;
}
export interface TrapToken { id: string; kind: string; prefix: string; placement: string; created_by: string; created_at: string; active: boolean }
export type TrapKind = "agent_token" | "api_key" | "s3_key" | "ssh_key" | "webhook_secret";
export interface TrapHit { id: string; source: string; placement: string; ip_prefix: string; path: string; actor_user_id: string | null; response: string; at: string }

export type ForumKind = "question" | "post";
export interface ForumText { id: string; kind: ForumKind; status: string; author_id: string; anonymous: boolean; title?: string; body: string; removed_reason: string | null }

/** Errors the web and phone apps reported: which build, which kind of screen, a code and a number (support/crashes.py). */
export interface CrashRelease { platform: "web" | "ios" | "android"; release: string; count: number; kinds: number; last_day: string }
export interface CrashItem { platform: CrashRelease["platform"]; release: string; route: string; digest: string; count: number; last_day: string }
export interface CrashCounts { since: string; days: number; total: number; different: number; releases: CrashRelease[]; items: CrashItem[] }

/** The staff "Health" screen (staffaudit/health.py). Numbers of people are ranges of five. */
export type HealthState = "ok" | "warn" | "down";
export interface Range { low: number; text: string }
export interface SlowRoute { method: string; route: string; requests: number; errors: number; p50_ms: number; p95_ms: number }
export interface FeatureWeek {
  module: string; channel: string; switched_at: string; week_over: boolean;
  numbers: { used: Range; acted: Range; reports: Range; opted_out: Range; requests: number; errors: number; error_rate: number | null; p95_ms: number | null };
}
export interface ServiceHealth {
  checked_at: string; overall: HealthState; slow_ms: number;
  status: { key: string; label: string; state: HealthState; text: string }[];
  day: { requests: number; errors: number; error_rate: number | null; p95_ms: number | null };
  slowest: SlowRoute[];
  queues: { events_waiting: number; events_dead: number; tasks_waiting: number; tasks_dead: number; oldest_event_waiting_s: number | null };
  features: FeatureWeek[];
}

export const staffOps = {
  // accounts
  provisioning: () => http.get<ProvisioningList>("/account/admin/provisioning"),
  retryProvisioning: (userId: string) => http.post<ProvisioningRow>(`/account/admin/provisioning/${e(userId)}/retry`),
  retryAllProvisioning: () => http.post<{ retried: number }>("/account/admin/provisioning/retry"),
  erasures: (status: "in_progress" | "complete" = "in_progress") => http.get<StaffErasure[]>("/account/admin/erasures", { status }),
  retryErasure: (id: string) => http.post<StaffErasure>(`/account/admin/erasures/${e(id)}/retry`),
  engines: (userId: string) => http.get<EngineStatus>(`/account/admin/users/${e(userId)}/engines`),
  resyncEngines: (userId: string) => http.post<EngineStatus>(`/account/admin/users/${e(userId)}/engines/resync`),
  resetAgeCheck: (userId: string, reason: string) => http.post<AgeStatus>(`/account/admin/users/${e(userId)}/age-check/reset`, { reason }),
  // delivery
  crashes: (days: number) => http.get<CrashCounts>("/support/crashes", { days }),
  health: () => http.get<ServiceHealth>("/staffaudit/health"),
  deadItems: (kind: string) => http.get<DeadItems>("/staffaudit/outbox/dead/items", { kind }),
  reconcile: () => http.post<Record<string, unknown>>("/reconcile/run"),
  closeDueVotes: () => http.post<{ closed: unknown }>("/governance/admin/close-due"),
  // safety
  mailHealth: () => http.get<MailHealth>("/notifications/mail-health"),
  safetyChecks: () => http.get<SafetyChecks>("/staffaudit/safety-checks"),
  chatSafety: () => http.get<ChatSafety>("/bridge/chat-safety"),
  applyChatSafety: () => http.post<ChatSafety>("/bridge/chat-safety/apply"),
  switches: () => http.get<KillSwitch[]>("/tripwire/switches"),
  setSwitch: (name: string, on: boolean, reason: string) => http.put<KillSwitch>(`/tripwire/switches/${e(name)}`, { on, reason }),
  /** What is switched on in this release (core/release_routes.py). Read only: it changes with a deployment. */
  release: () => http.get<ReleaseState>("/admin/release"),
  // alarms (traps for intruders)
  trapHits: () => http.get<TrapHit[]>("/tripwire/hits"),
  traps: () => http.get<TrapToken[]>("/tripwire/honeytokens"),
  mintTrap: (kind: TrapKind, placement: string) => http.post<TrapToken & { secret: string; notice: string }>("/tripwire/honeytokens", { kind, placement }),
  retireTrap: (id: string) => http.post<TrapToken>(`/tripwire/honeytokens/${e(id)}/retire`),
  markTrapGroup: (groupId: string, label: string) => http.put<{ group_id: string; label: string }>(`/tripwire/decoy-groups/${e(groupId)}`, { label }),
  unmarkTrapGroup: (groupId: string) => http.del<{ group_id: string; removed: boolean }>(`/tripwire/decoy-groups/${e(groupId)}`),
  // staff access
  log: (limit = 50, offset = 0) => http.get<StaffLogRow[]>("/staffaudit/log", { limit, offset }),
  accessRequests: () => http.get<AccessRequest[]>("/staffaudit/break-glass"),
  requestAccess: (r: { action: string; subject_user_ids: string[]; resource_type: string; resource_id: string; reason: string }) =>
    http.post<AccessRequest>("/staffaudit/break-glass", r),
  decideAccess: (id: string, approve: boolean) => http.post<AccessRequest>(`/staffaudit/break-glass/${e(id)}/${approve ? "approve" : "deny"}`),
  // reported forum text (each read is logged)
  forumText: (kind: ForumKind, id: string) => http.get<ForumText>(`/questions/staff/${kind}/${e(id)}`),
  setForumRemoved: (kind: ForumKind, id: string, removed: boolean, reason: string) =>
    http.post<unknown>(`/questions/staff/${kind}/${e(id)}`, { removed, reason }),
  // reputation
  revokeAward: (awardId: string, reason: string) => http.post<unknown>(`/reputation/awards/${e(awardId)}/revoke`, { reason }),
  setNod: (userId: string, value: boolean) => http.post<unknown>(`/reputation/admin/users/${e(userId)}/bombadil-nod`, { value }),
};
