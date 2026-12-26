// Matches services/agora/modules/ledger/router.py: logged work, credit, and agreements between the people of a group.
import { http } from "./http";

export const CONTRIBUTION_KINDS = ["idea", "data", "code", "writing", "analysis", "review", "funding", "supervision", "other"] as const;
export type ContributionKind = (typeof CONTRIBUTION_KINDS)[number];
export const KIND_LABEL: Record<ContributionKind, string> = { idea: "Idea", data: "Data", code: "Code", writing: "Writing", analysis: "Analysis",
  review: "Review", funding: "Funding", supervision: "Supervision", other: "Other" };
export interface Contribution {
  id: string; group_id: string; subject_id: string; user_id: string; name: string; kind: ContributionKind; description: string; links: string[];
  hashes: string[]; credit_roles: string[];
  /** `date`: what the author states. `logged_at`: when Agora wrote it down; nobody can choose it. */
  date: string; logged_at?: string; corrects_id: string | null; corrected_by: string | null; retracted: boolean;
  status: "unconfirmed" | "confirmed" | "disputed" | "superseded"; mine: boolean; my_verdict: "confirm" | "dispute" | null;
  reviews: { user_id: string; name: string; verdict: "confirm" | "dispute"; note: string; at: string }[];
}
export interface ContributionIn { group_id: string; subject_id: string; kind: string; description: string; links?: string[]; hashes?: string[]; date?: string; corrects_id?: string; credit_roles?: string[] }
export interface Subject { subject_id: string; label: string; entries: number; unconfirmed: number; disputed: number; last_date: string }
export interface Credit { subject_id: string; confirmed: number; unconfirmed: number; disputed: number; statement: string; note: string;
  authors: { user_id: string; name: string; roles: string[]; contributions: number }[] }
export interface Mapping { roles: string[]; mapping: Record<string, string[]>; can_edit: boolean }

export type Sections = Record<string, string>;
export interface Template { sections: Sections; labels: Record<string, string>; order: string[]; disclaimer: string; max_section_length: number; max_extra_sections: number }
export type AgreementStatus = "draft" | "proposed" | "active" | "ended";
export interface AgreementVersion {
  version: number; status: string; sections: Sections; authorship_order: string[]; parties: string[]; signed_by: string[];
  signatures: { user_id: string; signed_at: string }[]; change_note: string; content_sha256: string; sha256: string | null; seal_id: string | null;
  created_by: string; created_at: string; returned: { by: string; reason: string; at: string } | null;
}
export interface Agreement {
  id: string; group_id: string; title: string; status: AgreementStatus; current_version: number; active_version: number | null; disclaimer: string;
  created_by: string; end_reason: string; ended_by: string | null; ended_at: string | null; versions: AgreementVersion[]; people: Record<string, string>;
  my_turn: boolean; can_end: boolean; former_member: boolean; membership_changes: { joined: string[]; left: string[] };
}
export interface Diff {
  from: number; to: number; changed: boolean; people: Record<string, string>;
  sections: { key: string; label: string; change?: string; lines: { op: "same" | "added" | "removed"; text: string }[] }[];
  authorship_order: { changed: boolean; from: string[]; to: string[] }; parties: { joined: string[]; left: string[] };
}
export interface FileOut { filename: string; media_type: string; content: string }

const g = (id: string) => `/ledger/groups/${encodeURIComponent(id)}`;
const a = (id: string) => `/ledger/agreements/${encodeURIComponent(id)}`;
const c = (id: string) => `/ledger/contributions/${encodeURIComponent(id)}`;
export const ledger = {
  contributions: (gid: string, subject_id?: string) => http.get<Contribution[]>(`${g(gid)}/contributions`, { subject_id, order: "newest" }),
  subjects: (gid: string) => http.get<Subject[]>(`${g(gid)}/subjects`),
  log: (body: ContributionIn) => http.post<Contribution>("/ledger/contributions", body),
  review: (id: string, verdict: "confirm" | "dispute", note = "") => http.post<unknown>(`${c(id)}/review`, { verdict, note }),
  retract: (id: string, note = "") => http.post<unknown>(`${c(id)}/retract`, { note }),
  credit: (gid: string, subject_id: string) => http.get<Credit>(`${g(gid)}/credit`, { subject_id }),
  creditFile: (gid: string, subject_id: string, format: "text" | "json" | "jats") => http.get<FileOut>(`${g(gid)}/credit-export`, { subject_id, format }),
  mapping: (gid: string) => http.get<Mapping>(`${g(gid)}/credit-mapping`),
  setMapping: (gid: string, kind: string, roles: string[]) => http.put<{ mapping: Record<string, string[]> }>(`${g(gid)}/credit-mapping/${encodeURIComponent(kind)}`, { roles }),
  template: () => http.get<Template>("/ledger/agreements/template"),
  agreements: (gid: string) => http.get<Agreement[]>(`${g(gid)}/agreements`),
  signedByMe: () => http.get<Agreement[]>("/ledger/agreements/signed"),
  agreement: (id: string) => http.get<Agreement>(a(id)),
  createAgreement: (body: { group_id: string; title: string; sections?: Sections; authorship_order?: string[] }) => http.post<Agreement>("/ledger/agreements", body),
  edit: (id: string, body: { title?: string; sections?: Sections; authorship_order?: string[]; change_note?: string; base_sha256?: string }) => http.patch<Agreement>(a(id), body),
  diff: (id: string, from: number, to: number) => http.get<Diff>(`${a(id)}/diff`, { old: from, new: to }),
  document: (id: string, version: number) => http.get<FileOut & { sealed_text: string | null; sha256: string | null }>(`${a(id)}/versions/${version}/document`),
  propose: (id: string) => http.post<Agreement>(`${a(id)}/propose`),
  sign: (id: string, version: number, content_sha256: string) => http.post<{ activated: boolean; agreement: Agreement }>(`${a(id)}/sign`, { version, content_sha256 }),
  withdraw: (id: string, reason: string) => http.post<Agreement>(`${a(id)}/withdraw`, { reason }),
  amend: (id: string, change_note: string) => http.post<Agreement>(`${a(id)}/amend`, { change_note }),
  end: (id: string, reason: string) => http.post<Agreement>(`${a(id)}/end`, { reason }),
};
