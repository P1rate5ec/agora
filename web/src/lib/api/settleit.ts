// Matches services/agora/modules/settleit/router.py (API prefix /v1).
import { http } from "./http";

export type SettleStatus = "invited" | "negotiating" | "sealed" | "lab_pending" | "running" | "resulted"
  | "declined" | "withdrawn" | "expired" | "cancelled";
export type Slot = "A" | "B";
export interface Dispute {
  id: string;
  topic: string;
  status: SettleStatus;
  party_a_id: string;
  party_b_id: string;
  current_version: number;
  sealed_version: number | null;
  lab_user_id: string | null;
  escrow_deal_id: string | null;
  escrow_note: string;
  publish_consent: string[];
  you: Slot | "runner";
  names: { A: string; B: string; runner: string | null };
  runner_is: Slot | "third" | null;
  /** Who said openly that they know the proposed or chosen runner. */
  runner_known_to?: Slot[];
  /** Only for the viewer it concerns, before they agree: they know this person too, and agreeing says so. */
  you_know_runner?: boolean;
  fee: { amount_minor: number; currency: string } | null;
  deadline_at: string | null;
  overdue: boolean;
  cancel_requested_by: Slot | null;
  created_at?: string;
  actions: string[];
  waiting_on: (Slot | "runner")[];
  turn: "you" | "other" | "either" | "runner" | "none";
  page?: SettlePage;
}
export interface SettleClaim {
  name: string;
  claim: string;
  would_change_mind: string;
  prediction: string;
  submitted: boolean;
  hidden: boolean;
  revised: boolean;
}
export interface SettleTest { version: number; protocol: string; outcomes: Record<string, string> }
export interface SettleResult {
  outcome: string;
  outcome_means: string | null;
  observations: string;
  evidence_url: string;
  data_sha256: string | null;
  standing: "waiting" | "acknowledged" | "contested" | "no_answer";
  answers: Partial<Record<Slot, { verdict: "acknowledged" | "contested"; reason: string }>>;
  answer_by: string | null;
}
export interface SettlePage {
  id: string;
  topic: string;
  status: SettleStatus;
  claims_and_predictions: Record<Slot, SettleClaim>;
  agreed_test: (SettleTest & { sealed_sha256: string | null; seal_id: string | null }) | null;
  proposed_test: (SettleTest & { proposed_by: Slot | "?"; signed_by: Slot[]; /** Fingerprint of the test and both claims as shown; sent back when signing. */ agreement: string | null }) | null;
  result: SettleResult | null;
  runner_known_to?: Slot[];
  responses: { party: Slot | "?"; text: string }[];
  paid_available: boolean;
  publish_available: boolean;
  /** Agora staff took the published record down: it cannot be published again. */
  taken_down?: boolean;
  note: string;
}
export interface Candidate { user_id: string; display_name: string; why: string }
export interface ClaimIn { claim: string; would_change_mind: string; prediction: string }
export interface TestIn { protocol: string; success_criteria: Record<string, string>; inconclusive_criteria: string }
export interface ResultIn { outcome: string; observations: string; evidence_url: string; data_sha256: string | null }

const e = encodeURIComponent;
const d = (id: string, tail = "") => `/settleit/disputes/${e(id)}${tail}`;

export const settleit = {
  list: (offset = 0, limit = 20) => http.get<Dispute[]>("/settleit/disputes", { limit, offset }),
  get: (id: string) => http.get<Dispute>(d(id)),
  create: (other_user_id: string, topic: string) => http.post<Dispute>("/settleit/disputes", { other_user_id, topic }),
  respondInvite: (id: string, accept: boolean) => http.post<Dispute>(d(id, "/respond"), { accept }),
  withdraw: (id: string) => http.post<Dispute>(d(id, "/withdraw")),
  keepRunning: (id: string) => http.post<Dispute>(d(id, "/keep-running")),
  claim: (id: string, b: ClaimIn) => http.put<ClaimIn>(d(id, "/claim"), b),
  propose: (id: string, b: TestIn) => http.post<{ version: number }>(d(id, "/tests"), b),
  sign: (id: string, version: number, agreement?: string | null) => http.post<Dispute>(d(id, "/sign"), { version, agreement: agreement ?? null }),
  unsign: (id: string) => http.del<Dispute>(d(id, "/sign")),
  candidates: (id: string, q = "") => http.get<Candidate[]>(d(id, "/lab-candidates"), { q: q || undefined }),
  /** The viewer's own connections and group members who could run it. */
  circle: (id: string, q = "") => http.get<Candidate[]>(d(id, "/lab-circle"), { q: q || undefined }),
  proposeRunner: (id: string, lab_user_id: string, fee?: { amount_minor: number; currency: string }, fromCircle = false) =>
    http.post<Dispute>(d(id, "/lab"), { lab_user_id, ...(fee ?? {}), ...(fromCircle ? { from_circle: true } : {}) }),
  approveRunner: (id: string, knowThem = false) => http.post<Dispute>(d(id, "/lab/approve"), { know_them: knowThem }),
  rejectRunner: (id: string) => http.post<Dispute>(d(id, "/lab/reject")),
  answerRun: (id: string, accept: boolean) => http.post<{ id: string }>(d(id, "/lab/answer"), { accept }),
  stepDown: (id: string) => http.post<{ id: string }>(d(id, "/lab/step-down")),
  result: (id: string, b: ResultIn) => http.post<unknown>(d(id, "/result"), b),
  answerResult: (id: string, verdict: "acknowledged" | "contested", reason = "") =>
    http.post<Dispute>(d(id, "/result/answer"), { verdict, reason }),
  respond: (id: string, text: string) => http.post<unknown>(d(id, "/responses"), { text }),
  publish: (id: string, publish: boolean) => http.put<Dispute>(d(id, "/publish"), { publish }),
  report: (id: string, details: string) => http.post<{ status: string }>(`/settleit/reports/${e(id)}`, { details }),
  published: (id: string) => http.get<SettlePage>(`/settleit/public/${e(id)}`),
};
