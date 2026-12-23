// Staff side of invites (services/agora/modules/waitlist/invite_routes.py, /waitlist/admin/invites*). Human admins only;
// every call is written to the staff audit trail.
import { http } from "./http";
import type { DoorState } from "./admission";

export type InviteStatus = "invited" | "joined" | "expired" | "waiting" | "unsure" | "refused" | "revoked";
export interface Invite {
  id: string; kind: "email" | "link"; /** Shortened; null for a hand-over link or someone who left the waitlist. */ address: string | null;
  status: InviteStatus; created_at: string; sent_at: string | null; expires_at: string | null; joined_at: string | null;
}
export interface AdmissionOverview {
  mode: "invite" | "open" | "paused"; state: DoorState; paused_by_switch: boolean; switch: string; member_limit: number | null;
  members: number; places_left: number | null; problems: string[];
}
/** Why queued invites wait: settings, the door, or the shared e-mail limits (waitlist/sending.py). */
export type HeldReason = "email" | "paused" | "full" | "held_by_staff" | "refusals" | "daily_budget" | "hourly_budget";
export interface InviteOverview {
  counts: Record<InviteStatus, number>; eligible_by_field: Record<string, number>; admission: AdmissionOverview | null;
  problems: string[]; email: "real" | "fake"; held: HeldReason | null; invite_days: number; max_batch: number; items: Invite[];
}
export interface InvitePreview { eligible: number; will_invite: number; open_invites: number; places_left: number | null }

const BASE = "/waitlist/admin/invites";
export const invitesAdmin = {
  overview: (status?: InviteStatus, limit = 50) => http.get<InviteOverview>(BASE, { status, limit }),
  preview: (count: number, field?: string) => http.post<InvitePreview>(`${BASE}/preview`, { count, field: field || null }),
  batch: (count: number, field: string | undefined, reason: string) => http.post<{ queued: number }>(`${BASE}/batch`, { count, field: field || null, reason }),
  one: (email: string, reason: string) => http.post<{ result: "queued" | "already" | "member"; invite: Invite | null }>(`${BASE}/one`, { email, reason }),
  link: (reason: string) => http.post<{ code: string; url: string; invite: Invite }>(`${BASE}/link`, { reason }),
  resend: (id: string) => http.post<Invite>(`${BASE}/${encodeURIComponent(id)}/resend`),
  revoke: (id: string) => http.post<Invite>(`${BASE}/${encodeURIComponent(id)}/revoke`),
};
