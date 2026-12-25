// Matches services/agora/modules/pilotmatch/router.py: tool makers and the labs that try their tools.
import { http } from "./http";

const e = encodeURIComponent;
const B = "/pilotmatch";
export const PAGE = 30;

export type Evaluation = "none" | "score" | "neutral_ground";
export interface PilotOffers { free_access: boolean; coauthorship: boolean; /** US cents, one lab. */ payment_minor: number; support: string }
export interface PilotIn {
  title: string; tool_description: string; field: string; method: string; requirements: string; time_needed: string;
  offers: PilotOffers; data_terms: { where_data_stays: string; evaluation: Evaluation }; target_labs: number;
  window_start: string | null; window_end: string | null;
}
/** What everyone in a pilot sees. Older rows may miss an offer or a term. */
export interface PilotTerms extends Omit<PilotIn, "offers" | "data_terms"> {
  id: string; status: "draft" | "open" | "closed"; created_at: string; statement: string;
  offers: Partial<PilotOffers>; data_terms: Partial<PilotIn["data_terms"]>;
}
export type InviteStatus = "invited" | "accepted" | "declined" | "completed" | "expired";
export type CheckinStatus = "on_track" | "blocked" | "done";
export interface Checkin { status: CheckinStatus; hours_spent: number; note: string; at: string }
export type PilotOutcome = "worked" | "partly" | "did_not";
export interface Feedback {
  invite_id: string; outcome: PilotOutcome; time_saved_hours: number; blockers: string; comments: string; publish_verdict: boolean; verdict_text: string;
}
export type FeedbackIn = Omit<Feedback, "invite_id">;
/** The terms as they were when the lab said yes; `sha256` proves they did not change. */
export interface Agreement {
  title: string; tool: string; requirements: string; offers: Partial<PilotOffers>; data_terms: Partial<PilotIn["data_terms"]>;
  time_needed: string; window: [string | null, string | null]; lab_name: string; statement: string; sha256: string; accepted_at: string;
}
export interface LabProgress {
  invite_id: string; status: InviteStatus; lab_name?: string; escrow_deal_id?: string | null; agreement?: Agreement | null;
  checkins?: Checkin[]; feedback?: Feedback | null;
}
export interface MakerPilot extends PilotTerms { counts: Record<InviteStatus, number>; labs: LabProgress[] }
export interface InviteRow {
  invite_id: string; group_id: string; group_name: string; status: InviteStatus; title: string; i_can_answer: boolean;
  maker_name: string | null; created_at: string; pilot: PilotTerms;
}
export interface Invite {
  invite_id: string; status: InviteStatus; group_id: string; group_name: string; i_can_answer: boolean;
  maker_id: string | null; maker_name: string | null; pilot: PilotTerms; agreement: Agreement | null;
  escrow_deal_id: string | null; /** null: no payment offered. false: offered, but no Deal card exists. */ payment_set_up: boolean | null;
}
export interface Lab { group_id: string; name: string; enabled: boolean; monthly_cap: number }
export interface PilotVerdict { id: string; title: string; field: string; outcome: PilotOutcome; verdict: string; lab: string; at: string }

export const pilotmatch = {
  options: () => http.get<{ payment_available: boolean; evaluations: Evaluation[] }>(`${B}/options`),
  labs: () => http.get<Lab[]>(`${B}/groups`),
  setLab: (groupId: string, enabled: boolean, monthlyCap: number) =>
    http.put<{ group_id: string; enabled: boolean; monthly_cap: number }>(`${B}/groups/${e(groupId)}/optin`, { enabled, monthly_cap: monthlyCap }),
  create: (body: PilotIn) => http.post<MakerPilot>(`${B}/pilots`, body),
  update: (id: string, body: PilotIn) => http.put<MakerPilot>(`${B}/pilots/${e(id)}`, body),
  mine: (offset = 0) => http.get<MakerPilot[]>(`${B}/pilots/mine`, { limit: PAGE, offset }),
  get: (id: string) => http.get<MakerPilot>(`${B}/pilots/${e(id)}`),
  open: (id: string) => http.post<MakerPilot>(`${B}/pilots/${e(id)}/open`),
  close: (id: string) => http.post<MakerPilot>(`${B}/pilots/${e(id)}/close`),
  verdicts: (offset = 0) => http.get<PilotVerdict[]>(`${B}/verdicts`, { limit: PAGE, offset }),
  inbox: (offset = 0) => http.get<InviteRow[]>(`${B}/inbox`, { limit: PAGE, offset }),
  invite: (id: string) => http.get<Invite>(`${B}/invites/${e(id)}`),
  accept: (id: string) => http.post<unknown>(`${B}/invites/${e(id)}/accept`, { accept_terms: true }),
  decline: (id: string) => http.post<unknown>(`${B}/invites/${e(id)}/decline`),
  checkins: (id: string) => http.get<Checkin[]>(`${B}/invites/${e(id)}/checkins`),
  checkin: (id: string, body: { status: CheckinStatus; hours_spent: number; note: string }) => http.post<unknown>(`${B}/invites/${e(id)}/checkins`, body),
  feedback: (id: string) => http.get<Feedback | null>(`${B}/invites/${e(id)}/feedback`),
  sendFeedback: (id: string, body: FeedbackIn) => http.post<Feedback>(`${B}/invites/${e(id)}/feedback`, body),
};
