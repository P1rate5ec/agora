// Matches services/agora/modules/secondopinion/router.py.
import { http } from "./http";

export interface EscalateIn {
  question: string;
  context_kind: string;
  context_id?: string;
  group_id?: string;
  max_price_minor?: number;
  deadline_minutes?: number;
  confidential?: boolean;
  exclude_institutions?: string[];
}
export type EscalationState = "team" | "experts" | "claimed" | "answered" | "accepted" | "rejected" | "expired" | "cancelled" | "closed";
export interface Answer {
  text: string | null;
  withheld: string | null;
  confidence: number | null;
  references: string[];
  answered_at: string | null;
  step: string | null;
  responder: {
    user_id: string;
    display_name: string;
    verified?: boolean;
    fields?: string[];
    evidence?: { relevant_works: number; titles: string[] };
  };
}
/** One shape for the three viewers; `role` says which and `actions` what the API accepts right now. */
export interface Escalation {
  id: string;
  state: EscalationState;
  role: "requester" | "helper" | "candidate";
  actions: string[];
  question: string | null;
  confidential: boolean;
  created_at: string | null;
  teaser?: string;
  step?: "team" | "experts";
  your_status?: string;
  requires_confidentiality?: boolean;
  step_deadline: string | null;
  review_until?: string | null;
  answered_at?: string | null;
  accepted?: boolean | null;
  accepted_by?: "requester" | "auto" | null;
  helpful?: boolean | null;
  claimed_step?: "team" | "experts" | null;
  candidates_asked?: number;
  ended_why?: string | null;
  /** Said to a helper when the question itself is gone. */
  closed_note?: string | null;
  answer?: Answer | null;
}
export interface AuditRow { action: string; actor_is_you: boolean; at: string }
export interface Expert {
  fields: string[];
  available: boolean;
  availability_note: string;
  institution: string;
  accepts_confidential: boolean;
  weekly_cap: number;
  taken_this_week: number;
  verified: boolean;
  evidence: { n_works?: number; fields?: Record<string, { n: number; titles: string[] }> };
  quality: { answers: number; acceptance_rate: number | null; avg_response_minutes: number | null };
}
export interface ExpertIn {
  fields: string[];
  available: boolean;
  availability_note: string;
  institution: string;
  accepts_confidential: boolean;
  weekly_cap: number;
}
export const REPORT_REASONS = [
  { value: "spam", label: "Spam" }, { value: "harassment", label: "Harassment" }, { value: "hate", label: "Hate" },
  { value: "scam", label: "Scam" }, { value: "impersonation", label: "Pretending to be someone else" },
  { value: "other", label: "Something else" },
] as const;

const one = (id: string) => `/secondopinion/escalations/${encodeURIComponent(id)}`;

export const secondopinion = {
  escalate: (body: EscalateIn) => http.post<Escalation>("/secondopinion/escalations", body),
  mine: (offset = 0, limit = 20) => http.get<Escalation[]>("/secondopinion/escalations/mine", { offset, limit }),
  inbox: (offset = 0, limit = 20) => http.get<Escalation[]>("/secondopinion/inbox", { offset, limit }),
  get: (id: string) => http.get<Escalation>(one(id)),
  history: (id: string) => http.get<AuditRow[]>(`${one(id)}/audit`),
  claim: (id: string, agree_confidentiality: boolean) => http.post<Escalation>(`${one(id)}/claim`, { agree_confidentiality }),
  decline: (id: string) => http.post<unknown>(`${one(id)}/decline`),
  release: (id: string) => http.post<unknown>(`${one(id)}/release`),
  answer: (id: string, body: { text: string; confidence?: number; references: string[] }) => http.post<Escalation>(`${one(id)}/answer`, body),
  accept: (id: string, accepted: boolean, reason = "") => http.post<Escalation>(`${one(id)}/accept`, { accepted, reason }),
  /** The rating alone names nobody; the note is sent only together with the name. */
  helpful: (id: string, helpful: boolean, show_name = false, note = "") => http.post<unknown>(`${one(id)}/helpful`, { helpful, show_name, note }),
  cancel: (id: string) => http.post<Escalation>(`${one(id)}/cancel`),
  report: (id: string, reason: string, details: string) => http.post<unknown>(`${one(id)}/report`, { reason, details }),
  expert: () => http.get<Expert>("/secondopinion/expert"),
  saveExpert: (body: ExpertIn) => http.put<Expert>("/secondopinion/expert", body),
  leaveExperts: () => http.del<unknown>("/secondopinion/expert"),
};
