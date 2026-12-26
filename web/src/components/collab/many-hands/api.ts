// Calls and shapes for Many Hands (services/agora/modules/manyhands/router.py).
import { http } from "@/lib/api/http";

export type FieldType = "number" | "integer" | "string" | "boolean" | "enum";
export interface FieldSpec { type: FieldType; required?: boolean; help?: string; min?: number; max?: number; max_length?: number; values?: string[] }
/** `order`: the field names as the proposer wrote them (the server's database does not keep object key order). */
export interface DataSchema { fields: Record<string, FieldSpec>; max_rows?: number; order?: string[] }
export type Rule = "alphabetical_by_lab" | "submission_order" | "proposer_first_then_alphabetical" | "proposer_first_then_submission_order";
export type StudyStatus = "draft" | "recruiting" | "closed" | "released" | "cancelled";
export type EthicsStatus = "pending" | "approved" | "not_required";
export type Value = string | number | boolean;
export type Row = Record<string, Value>;
export interface RowError { row: number | null; field: string | null; message: string }

export interface StudyInput {
  title: string; summary: string; protocol: string; materials: string[]; required_methods: string[]; data_schema: DataSchema;
  target_labs: number; min_labs: number; ethics_required: boolean; deadline: string | null; authorship_rule: Rule;
  authorship_terms: string; group_id: string | null;
}
export interface StudySummary {
  id: string; title: string; summary: string; status: StudyStatus; deadline: string | null; target_labs: number;
  min_labs: number; labs_signed: number; proposer_name: string; required_methods: string[]; ethics_required: boolean;
}
export interface You {
  role: "proposer" | "lab" | "invited" | "visitor";
  lab_id?: string; lab_name?: string; group_id?: string; status?: "accepted" | "submitted" | "dropped"; signer?: boolean;
  needs_signer?: boolean; can_withdraw?: boolean; ethics_status?: EthicsStatus; ethics_ref?: string; in_results?: boolean;
}
export interface Study extends StudySummary {
  protocol: string; materials: string[]; data_schema: DataSchema; authorship_rule: Rule; authorship_terms: string;
  terms: string; terms_hash: string | null; protocol_version: number; protocol_hash: string | null; seal_id: string | null;
  disclaimer: string; past_deadline: boolean; cancelled_reason: string; you: You; group_id?: string | null;
  manuscript_id?: string | null; release_ready?: boolean; release_reason?: string; problems?: { code: string; text: string }[];
}
export interface LabRow {
  lab_id: string; lab_name: string; status: "accepted" | "submitted" | "dropped" | "missed"; signed_at: string; signer_name: string;
  ethics_status: EthicsStatus; ethics_ref: string; dropped_reason: string; needs_signer: boolean;
}
export interface Mine {
  proposed: { id: string; title: string; status: StudyStatus; deadline: string | null; labs_signed: number; target_labs: number }[];
  labs: { study_id: string; lab_id: string; status: string; lab_name: string; title: string; study_status: StudyStatus; deadline: string | null; signer: boolean }[];
  invites: { study_id: string; why: string; title: string; deadline: string | null }[];
}
export interface Submission { submission_id: string; sha256: string; seal_id: string | null; late: boolean; submitted_at?: string; rows: Row[] | null; deviations: string[] }
export interface FieldSummary {
  type: FieldType; n: number; mean?: number; sd?: number | null; min?: number; max?: number; mean_of_lab_means?: number;
  counts?: Record<string, number>; other_values?: number;
}
export interface Person { user_id: string; lab: string; name: string; role?: "lab" | "proposer" }
export interface Results {
  pooled: {
    labs: number; rows: number; fields: Record<string, FieldSummary>; per_lab: Record<string, Record<string, number>>;
    deviations: Record<string, string[]>; late_labs: string[]; authors: Person[]; acknowledged: Person[];
  };
  released_at: string | null; manuscript_id: string | null;
}

const base = (id: string) => `/manyhands/studies/${encodeURIComponent(id)}`;

export const manyhands = {
  open: (offset = 0, limit = 20) => http.get<StudySummary[]>("/manyhands/studies", { limit, offset }),
  mine: () => http.get<Mine>("/manyhands/mine"),
  get: (id: string) => http.get<Study>(base(id)),
  create: (body: StudyInput) => http.post<Study>("/manyhands/studies", body),
  edit: (id: string, body: Partial<StudyInput>) => http.patch<Study>(base(id), body),
  remove: (id: string) => http.del<void>(base(id)),
  action: (id: string, name: "freeze" | "close-signups" | "reopen-signups" | "retry") => http.post<Study>(`${base(id)}/${name}`, {}),
  cancel: (id: string, reason: string) => http.post<Study>(`${base(id)}/cancel`, { reason }),
  deadline: (id: string, deadline: string) => http.post<Study>(`${base(id)}/deadline`, { deadline }),
  release: (id: string) => http.post<{ status: string }>(`${base(id)}/release`, {}),
  recruit: (id: string, query: string, limit: number) =>
    http.post<{ invited: { user_id: string; name: string; why: string }[] }>(`${base(id)}/recruit`, { query: query || null, limit }),
  join: (id: string, body: { group_id: string; terms_hash: string; signed_name: string; ethics: { status: EthicsStatus; reference: string } }) =>
    http.post<{ lab_id: string }>(`${base(id)}/join`, body),
  decline: (id: string) => http.post<unknown>(`${base(id)}/decline`, {}),
  ethics: (id: string, status: EthicsStatus, reference: string) => http.post<unknown>(`${base(id)}/ethics`, { status, reference }),
  dropout: (id: string, reason: string) => http.post<unknown>(`${base(id)}/dropout`, { reason }),
  labs: (id: string) => http.get<LabRow[]>(`${base(id)}/labs`),
  check: (id: string, data: Row[]) => http.post<{ ok: boolean; errors: RowError[] }>(`${base(id)}/submissions/check`, { data }),
  submit: (id: string, data: Row[], protocol_version: number, deviations: string[]) =>
    http.post<unknown>(`${base(id)}/submissions`, { data, protocol_version, deviations }),
  submission: (id: string) => http.get<Submission>(`${base(id)}/submissions/mine`),
  results: (id: string) => http.get<Results>(`${base(id)}/results`),
};
