// Joining Agora: services/agora/modules/account/admission_routes.py and waitlist/invite_routes.py (public parts), and
// the record of accepted terms. The public calls never carry a member token (publicRequest).
import { ApiError, http } from "./http";
import { publicRequest } from "./public";

/** What someone new meets now. */
export type DoorState = "open" | "invite_only" | "paused" | "full";
export interface Admission { admitted: boolean; state: DoorState }
export interface TermsStatus {
  version: string; accepted_at: string | null; needs_acceptance: boolean; accepted_before: boolean; required: boolean;
}
export type InviteCheck = "ready" | "invalid" | "paused" | "full";
/** Why `POST /account/confirm-age` did not admit someone (`code` beside `detail`); null: another kind of error. */
export type DoorRefusal = "invite_required" | "invite_invalid" | "paused" | "full" | "terms_required" | "terms_changed";
const REFUSALS: readonly string[] = ["invite_required", "invite_invalid", "paused", "full", "terms_required", "terms_changed"];

export function doorRefusal(e: unknown): DoorRefusal | null {
  const code = e instanceof ApiError ? (e.body as { code?: unknown } | undefined)?.code : undefined;
  return typeof code === "string" && REFUSALS.includes(code) ? (code as DoorRefusal) : null;
}

export const admission = {
  state: async () => (await publicRequest<{ state: DoorState }>("GET", "/account/admission")).state,
  checkInvite: async (code: string) => (await publicRequest<{ status: InviteCheck }>("POST", "/waitlist/invites/check", { code })).status,
  acceptTerms: (version: string) => http.post<TermsStatus>("/account/terms/accept", { version }),
};
