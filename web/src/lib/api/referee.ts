// Matches services/agora/modules/referee/router.py. The other side's text, its hash, who acted for it and when are never
// in these answers; a person's own text is only ever sent, never read back.
import { http } from "./http";

export type RefereeSide = "a" | "b";
export type RefereeStatus = "proposed" | "approved" | "done" | "cancelled" | "expired";
export type RefereeAnswer = "yes" | "no" | "cannot_say";
export interface RefereeParty { kind: "user" | "group"; id: string; name: string | null }
export interface RefereeSession {
  session_id: string; status: RefereeStatus; purpose: string; version: number;
  party_a: RefereeParty; party_b: RefereeParty; questions: { id: string; text: string }[];
  approved_by_sides: RefereeSide[]; secrets_submitted: RefereeSide[]; answers: Record<string, RefereeAnswer> | null;
  output_valid: boolean | null; runner: string | null; ran_at: string | null; erased_at: string | null;
  erasure_seal_id: string | null; created_at: string; expires_at: string | null;
  your_side: RefereeSide | null; can_act: boolean; waiting_for: RefereeSide[]; your_turn: boolean;
  can_edit_questions: boolean; can_cancel: boolean;
  my_secret?: { sha256: string; seal_id: string | null };
}
export interface RefereeInfo {
  available: boolean; where: "ground" | "local" | "hosted" | "demo"; text: string; overlap_only: boolean;
  max_secret_chars: number; max_questions: number; max_question_chars: number; cooldown_days: number;
}
export interface ScreenResult { ok: boolean; problems: Record<string, string[]>; notes: Record<string, string> }
export interface RefereeEvent { by: "you" | "your_side" | "other_side" | "referee"; action: string; at: string }

const S = "/referee/sessions";
const at = (id: string, step = "") => `${S}/${encodeURIComponent(id)}${step}`;

export const referee = {
  info: () => http.get<RefereeInfo>("/referee/info"),
  screen: (questions: string[]) => http.post<ScreenResult>("/referee/screen", { questions }),
  list: () => http.get<RefereeSession[]>(S),
  get: (id: string) => http.get<RefereeSession>(at(id)),
  propose: (party_a: { kind: string; id: string }, party_b: { kind: string; id: string }, questions: string[], purpose: string) =>
    http.post<RefereeSession>(S, { party_a, party_b, questions, purpose }),
  editQuestions: (id: string, questions: string[]) => http.put<RefereeSession>(at(id, "/questions"), { questions }),
  approve: (id: string, version: number) => http.post<RefereeSession>(at(id, "/approve"), { version }),
  submit: (id: string, content: string) => http.post<RefereeSession>(at(id, "/secret"), { content }),
  cancel: (id: string) => http.post<RefereeSession>(at(id, "/cancel")),
  history: (id: string) => http.get<RefereeEvent[]>(at(id, "/audit")),
};
