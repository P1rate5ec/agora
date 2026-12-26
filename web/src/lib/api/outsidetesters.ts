// Matches services/agora/modules/outsidetesters/router.py (its README explains roles, dates and what stays private).
import { http } from "./http";

export type Severity = "low" | "medium" | "high" | "critical";
export type RoomState = "real" | "practice" | "unavailable";
export type ProgrammeRole = "owner" | "arbiter" | "tester" | "visitor";
export type EnrollmentStatus = "pending" | "approved" | "rejected" | "withdrawn" | (string & {});
export type Todo = Partial<Record<"name_arbiter" | "add_system" | "requests" | "findings" | "overdue" | "unanswered" | "answered_no"
  | "start" | "answer_nomination" | "disputes", number>>;
export type ProgrammeAction = "vet" | "triage" | "set_target" | "close" | "replace_arbiter" | "answer_nomination" | "arbitrate"
  | "resign" | "enroll" | "leave" | "submit_finding" | "open_room";
export type FindingAction = "withdraw" | "dispute" | "publish_details" | "triage" | "publish_early" | "arrange_payout" | "arbitrate";
export type FindingStatus = "submitted" | "accepted" | "rejected" | "duplicate" | "withdrawn" | "disputed";

export interface Programme {
  id: string; owner_group_id: string; owner_group_name: string | null; title: string; model_label: string; domain: string;
  field: string; scope: string; rules: string; finding_definition: string; severity_scale: Severity[];
  bounty_table: Partial<Record<Severity, number>>; currency: string; arbiter_id: string; arbiter_name: string | null;
  arbiter_status: string; disclosure_days: number; triage_days: number; status: "awaiting_arbiter" | "open" | "closed";
  target_ready: boolean; target_version: number; created_at: string; closed_at: string | null;
}
export interface RoomSession { id: string; status: string; real: boolean; questions: number; expires_at: string; started_at: string }
export interface ProgrammeDetail extends Programme {
  your_role: ProgrammeRole; can: ProgrammeAction[]; room: RoomState;
  enrollment: { id: string; status: EnrollmentStatus; evidence: string[]; note: string } | null; session: RoomSession | null;
}
export type OwnedProgramme = Programme & { you_manage: boolean; todo: Todo };
export type TestingProgramme = Programme & { your_status: EnrollmentStatus; todo: Todo };
export type JudgedProgramme = Programme & { todo: Todo };
export interface MyProgrammes { owned: OwnedProgramme[]; testing: TestingProgramme[]; arbitrating: JudgedProgramme[] }
export interface TesterOptions {
  paid_available: boolean; room: RoomState; domains: string[]; severities: Severity[]; currencies: string[]; arbiter_days: number;
  session_hours: number; max_questions: number; max_question_length: number; max_target_bytes: number; max_target_files: number;
}
export interface ProgrammeInput {
  owner_group_id: string; title: string; model_label: string; domain: string; field: string; scope: string; rules: string;
  finding_definition: string; bounty_table: Partial<Record<Severity, number>>; currency: string; arbiter_id: string;
  disclosure_days: number; triage_days: number;
}
export interface Candidate { user_id: string; display_name: string; fields: string[] }
export interface EnrollmentRow {
  id: string; tester_id: string; tester_name: string | null; status: EnrollmentStatus; evidence: string[]; note: string; asked_at: string | null;
}
export interface Evidence { probe_id: string; question: string; answer: string }
export interface Answer { probe_id: string; status: "answered" | "no_answer" | "withheld" | "practice"; real: boolean; answer: string }
export interface Finding {
  id: string; title: string; body: string; evidence: (Evidence & { real?: boolean })[]; severity_claimed: Severity; severity_final: Severity | null;
  status: FindingStatus; submitted_at: string; triage_due_at: string | null; triage_note: string; dispute_kind: string | null;
  dispute_statement: string; dispute_due_at: string | null; arbiter_note: string; decided_at: string | null; disclose_at: string;
  public: boolean; details_public: boolean; currency: string; payout_minor: number | null; payout_state: "none" | "deal" | "not_arranged";
  deal_id: string | null; extra_deal_id: string | null; your_role: ProgrammeRole; can: FindingAction[];
  duplicate_of?: string | null; suggested_duplicate_of?: string | null; tester_name?: string | null;
}
export interface FindingInput { title: string; body: string; severity: Severity; evidence: Evidence[] }
export interface TriageInput { decision: "accept" | "reject" | "duplicate"; severity?: Severity; note: string; duplicate_of?: string }
export interface Badge {
  text: string; note: string; verified_testers: number; accepted_findings: number; overdue_findings: number; disclosed: number;
}
export interface Disclosure { id: string; title: string; severity: Severity; status: string; submitted_at: string; accepted_at: string | null; details: string | null }

const B = "/outsidetesters";
const enc = encodeURIComponent;
const at = (id: string, path = "") => `${B}/programmes/${enc(id)}${path}`;
const one = (id: string, fid: string, path: string) => at(id, `/findings/${enc(fid)}${path}`);

export const outsideTesters = {
  options: () => http.get<TesterOptions>(`${B}/options`),
  mine: () => http.get<MyProgrammes>(`${B}/mine`),
  browse: (q: { q?: string; domain?: string; before?: string }) => http.get<{ items: Programme[]; next_before: string | null }>(`${B}/programmes`, q),
  arbiterCandidates: (group_id: string, q: string) => http.get<{ people: Candidate[]; left_out: boolean }>(`${B}/arbiter-candidates`, { group_id, q }),
  create: (body: ProgrammeInput) => http.post<ProgrammeDetail>(`${B}/programmes`, body),
  get: (id: string) => http.get<ProgrammeDetail>(at(id)),
  close: (id: string) => http.post<ProgrammeDetail>(at(id, "/close")),
  nameArbiter: (id: string, arbiter_id: string) => http.post<ProgrammeDetail>(at(id, "/arbiter"), { arbiter_id }),
  answerNomination: (id: string, accept: boolean) => http.post<unknown>(at(id, "/arbiter/respond"), { accept }),
  resign: (id: string) => http.post<unknown>(at(id, "/arbiter/resign")),
  setTarget: (id: string, files: Record<string, string>) => http.put<ProgrammeDetail>(at(id, "/target"), { files }),
  enroll: (id: string) => http.post<unknown>(at(id, "/enroll"), { agree_to_rules: true, independent: true }),
  leave: (id: string) => http.post<unknown>(at(id, "/leave")),
  enrollments: (id: string) => http.get<EnrollmentRow[]>(at(id, "/enrollments")),
  vet: (id: string, eid: string, approve: boolean, note: string) => http.post<unknown>(at(id, `/enrollments/${enc(eid)}/vet`), { approve, note }),
  openRoom: (id: string) => http.post<RoomSession>(at(id, "/sessions")),
  ask: (id: string, sid: string, question: string) => http.post<Answer>(at(id, `/sessions/${enc(sid)}/ask`), { question }),
  closeRoom: (id: string, sid: string) => http.post<RoomSession>(at(id, `/sessions/${enc(sid)}/close`)),
  findings: (id: string) => http.get<Finding[]>(at(id, "/findings")),
  submitFinding: (id: string, body: FindingInput) => http.post<Finding>(at(id, "/findings"), body),
  triage: (id: string, fid: string, body: TriageInput) => http.post<Finding>(one(id, fid, "/triage"), body),
  dispute: (id: string, fid: string, statement: string) => http.post<Finding>(one(id, fid, "/dispute"), { statement }),
  arbitrate: (id: string, fid: string, body: { accept: boolean; severity?: Severity; note: string }) => http.post<Finding>(one(id, fid, "/arbitrate"), body),
  withdrawFinding: (id: string, fid: string) => http.post<Finding>(one(id, fid, "/withdraw")),
  disclose: (id: string, fid: string) => http.post<Finding>(one(id, fid, "/disclose")),
  arrangePayout: (id: string, fid: string) => http.post<Finding>(one(id, fid, "/payout")),
  badge: (id: string) => http.get<Badge>(at(id, "/badge")),
  disclosures: (id: string) => http.get<Disclosure[]>(at(id, "/disclosures")),
};
