// Matches services/agora/modules/blindvalidation/router.py (its README explains the study's states and who sees what).
import type { FundOut } from "./escrow";
import { http } from "./http";

export type StudyState = "draft" | "prediction_sealed" | "lab_invited" | "lab_accepted" | "protocol_sealed" | "protocol_agreed"
  | "result_in" | "opened" | "cancelled" | "withdrawn" | "expired";
export type StudyRole = "team" | "lab";
export type Custody = "agora" | "team";
export type ReadingValue = "held" | "did_not_hold" | "unclear";
export type StudyAction = "seal_prediction" | "set_deadline" | "cancel" | "invite_lab" | "withdraw_invitation" | "send_protocol" | "fund"
  | "open_prediction" | "add_reading" | "publish" | "accept" | "decline" | "withdraw" | "agree_protocol" | "request_changes" | "submit_result";
export interface Reading { reading: ReadingValue; note?: string }
export interface Readings { team?: Reading; lab?: Reading; opened_late?: unknown }

export interface Study {
  id: string; title: string; field: string; state: StudyState; team_id: string; lab_id: string | null;
  team_name: string | null; lab_name: string | null; price_minor: number; currency: string; deal_id: string | null;
  funded_at: string | null; payment_state: "released" | "pending" | "refunded" | "refund_pending" | null;
  custody: Custody; prediction_sealed_at: string | null; protocol_sha256: string | null; protocol_version: number;
  change_request: string | null; result_deadline: string | null; result_at: string | null; invite_expires_at: string | null;
  open_by: string | null; opened_at: string | null; prediction_withheld: boolean; readings: Readings;
  publish_consent: Partial<Record<StudyRole, unknown>>; publish_at: string | null; published: boolean; published_at: string | null;
  ended_at: string | null; ended_note: string | null; created_at: string; your_role: StudyRole; waiting_on: StudyRole | null;
  actions: StudyAction[]; payment_rule: string; publish_rule: string;
}
export interface StudyOptions {
  paid_available: boolean; currencies: string[]; payment_rule: string; unpaid_rule: string; publish_rule: string;
  invite_days: number; open_days: number; publish_days: number; default_result_days: number; max_result_days: number;
}
export interface StudyInput {
  title: string; field: string; price_minor: number; currency: string; result_deadline?: string; agree_publication: true;
}
export interface SealedPrediction { payload_b64: string; custody: Custody; commitment?: string }
export interface LabCandidate { user_id: string; display_name: string; fields: string[]; methods: string[] }
export interface Opened { prediction_b64: string | null; prediction_withheld: boolean; result_b64: string | null }
export interface PublicStudy {
  id: string; title: string; field: string; published: true; published_at: string; opened_at: string | null;
  prediction_sealed_at: string | null; team_name: string | null; lab_name: string | null; paid: boolean;
  prediction_withheld: boolean; readings: Readings; protocol_sha256: string | null;
}
export interface PublicRecord extends PublicStudy { protocol_b64: string | null; prediction_b64: string | null; result_b64: string | null }

const B = "/blindvalidation";
const at = (id: string, path = "") => `${B}/studies/${encodeURIComponent(id)}${path}`;

export const blindValidation = {
  options: () => http.get<StudyOptions>(`${B}/options`),
  mine: () => http.get<Study[]>(`${B}/studies`),
  create: (body: StudyInput) => http.post<Study>(`${B}/studies`, body),
  get: (id: string) => http.get<Study>(at(id)),
  sealPrediction: (id: string, body: SealedPrediction) => http.post<Study>(at(id, "/prediction"), body),
  labCandidates: (id: string, q: string) => http.get<{ people: LabCandidate[]; left_out: boolean }>(at(id, "/lab-candidates"), { q }),
  inviteLab: (id: string, lab_id: string) => http.post<Study>(at(id, "/lab"), { lab_id }),
  accept: (id: string) => http.post<Study>(at(id, "/lab/accept"), { agree_publication: true, independent: true }),
  decline: (id: string) => http.post<{ left: true }>(at(id, "/lab/decline")),
  withdrawInvitation: (id: string) => http.post<Study>(at(id, "/lab/withdraw-invitation")),
  withdraw: (id: string, note: string) => http.post<{ left: true }>(at(id, "/lab/withdraw"), { note }),
  cancel: (id: string) => http.post<Study>(at(id, "/cancel")),
  setDeadline: (id: string, result_deadline: string) => http.post<Study>(at(id, "/deadline"), { result_deadline }),
  sendProtocol: (id: string, payload_b64: string) => http.post<Study>(at(id, "/protocol"), { payload_b64 }),
  protocol: (id: string) => http.get<{ protocol_b64: string }>(at(id, "/protocol")),
  /** The text and the date the lab read: refused when the team changed either since. */
  agreeProtocol: (id: string, protocol_sha256: string, result_deadline: string | null) => http.post<Study>(at(id, "/protocol/agree"), { protocol_sha256, result_deadline }),
  requestChanges: (id: string, note: string) => http.post<Study>(at(id, "/protocol/request-changes"), { note }),
  fund: (id: string) => http.post<FundOut>(at(id, "/fund")),
  submitResult: (id: string, payload_b64: string, protocol_sha256: string) => http.post<Study>(at(id, "/result"), { payload_b64, protocol_sha256 }),
  openPrediction: (id: string, key_b64: string) => http.post<Study>(at(id, "/open"), { key_b64 }),
  opened: (id: string) => http.get<Opened>(at(id, "/opened")),
  addReading: (id: string, reading: ReadingValue, note: string) => http.post<Study>(at(id, "/reading"), { reading, note }),
  publish: (id: string) => http.post<Study>(at(id, "/publish")),
  published: (before?: string) => http.get<{ items: PublicStudy[]; next_before: string | null }>(`${B}/public`, { before }),
  record: (id: string) => http.get<PublicRecord>(`${B}/public/${encodeURIComponent(id)}`),
};
