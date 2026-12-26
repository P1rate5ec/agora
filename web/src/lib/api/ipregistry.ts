// Matches services/agora/modules/ipregistry/{router,title_routes,change_routes}.py. Files are hashed in the browser.
import type { ProofFile } from "@/lib/evidence/proof";
import { http } from "./http";

export type RecordKind = "idea" | "dataset" | "code" | "result";
export type TitleKind = "dataset" | "model" | "code" | "analysis";
export type Visibility = "private" | "group" | "public";
export const ITEM_LABEL: Record<RecordKind | TitleKind, string> = { idea: "Idea", dataset: "Dataset", code: "Code", result: "Result", model: "Model", analysis: "Analysis" };
export const VISIBILITY_LABEL: Record<Visibility, string> = { private: "Only the people on it", group: "A group", public: "Every member" };
export type PersonState = "confirmed" | "waiting" | "named";

export interface IpSettings { titles_enabled: boolean; kinds: RecordKind[]; licenses: Record<string, string>; disclosure_warning: string; statement: string }
export interface Version { version: number; sha256: string | null; seal_id: string | null; note: string; at: string }
export interface Contributor { user_id: string | null; name: string; display_name: string; state: PersonState; roles: string[]; ledger_contribution_ids: string[] }
export interface IpRecord {
  id: string; owner_id: string; owner_name: string; kind: RecordKind; title: string; description: string; sha256: string | null; seal_id: string | null;
  timestamp: { at: string; methods: Record<string, string>; sandbox?: boolean } | null; license: string; license_name: string; license_text: string | null;
  contributors: Contributor[]; waiting_contributors: number; visibility: Visibility; group_id: string | null; patent_safe: boolean; version: number;
  created_at: string; statement: string; is_owner: boolean; my_answer_needed: boolean; can_export: boolean; versions?: Version[];
  ledger_contributions?: { id: string; kind: string; description: string; date: string; user_id: string; status: string }[];
}
export interface ContributorIn { user_id?: string | null; name?: string; roles: string[] }
export interface RecordIn { kind: string; title: string; description?: string; sha256: string; license: string; license_text?: string | null; contributors: ContributorIn[];
  visibility: Visibility; group_id?: string | null; ledger_subject_kind?: string; ledger_subject_id?: string; patent_safe?: boolean; acknowledge_disclosure?: boolean }
export interface RecordExport { format: string; exported_at: string; statement: string; purpose: string; how_to_verify: string; record: IpRecord; proof: ProofFile | null;
  earlier_proofs: { version: number; proof: ProofFile | null }[] }

export interface Licence { name: string; commercial: boolean | null; derivatives: boolean | null; share_alike: boolean | null; attribution: boolean | null; research_only: boolean | null; summary: string; official_url: string | null }
export interface Owner { user_id: string | null; name: string; display_name: string; share_bps: number; basis: string; state: PersonState }
export interface Edge { id: string; parent_title_id: string | null; parent: { title: string; item_kind: string; visible: boolean } | null; external: { name?: string; url?: string; kind?: string } | null;
  licence: string | null; evidence: string[]; consent_ref: string | null; has_consent_record: boolean; has_evidence: boolean; created_at: string }
export interface Terms { id: string; version: number; licence_key: string; licence_name: string; summary: string; official_url: string | null; text: string | null;
  properties: Record<string, unknown>; custom_text: string | null; active: boolean; created_at: string }
export interface Title {
  id: string; item_kind: TitleKind; title: string; sha256: string; seal_id: string | null; visibility: Visibility; group_id: string | null; created_by: string; created_by_name: string;
  owners: Owner[]; ownership_basis: string; contributor_ids: string[]; status: "asserted" | "confirmed" | "disputed"; status_label: string; cosigned_by: string[];
  awaiting_cosign: string[]; awaiting_count: number; derived_from: Edge[]; terms: Terms | null; version: number; versions: Version[]; created_at: string; statement: string;
  people: Record<string, string>; is_party: boolean; is_owner: boolean; is_creator: boolean; my_answer_needed: boolean; i_am_listed: boolean; i_object: boolean; patent_safe: boolean;
}
export interface OwnerIn { user_id?: string | null; name?: string; share_bps: number; basis?: string }
export interface TitleIn { item_kind: string; title: string; sha256: string; owners: OwnerIn[]; group_id?: string | null; contributor_ids: string[]; ownership_basis?: string; ledger_subject_id?: string; visibility: Visibility;
  patent_safe?: boolean; acknowledge_disclosure?: boolean }
export interface TermsIn { licence_key: string; field_of_use?: string | null; expires_on?: string | null; custom_text?: string | null; declared?: Record<string, boolean> | null;
  /** Own words on a page every member can see. */
  acknowledge_disclosure?: boolean }
export interface Change {
  id: string; title_id: string; kind: "transfer" | "owners" | "terms" | "public"; proposed_by: string; status: "open" | "done" | "declined" | "withdrawn" | "outdated";
  payload: { to_user_id?: string; share_bps?: number; note?: string; owners?: OwnerIn[]; contributor_ids?: string[] } & Partial<TermsIn>;
  needed: string[]; agreed: string[]; created_at: string; my_answer_needed: boolean; people: Record<string, string>; item?: Title;
}
export interface HistoryLine { id: string; kind: string; actor_id: string | null; data: Record<string, unknown>; at: string }
export interface TrailLine { at: string; source: string; kind: string; actor_id?: string | null; ref: Record<string, unknown>; description?: string }

const r = (id: string) => `/ipregistry/records/${encodeURIComponent(id)}`;
const t = (id: string) => `/ipregistry/titles/${encodeURIComponent(id)}`;
const ch = (id: string) => `/ipregistry/changes/${encodeURIComponent(id)}`;
type Records = Promise<{ records: IpRecord[]; statement: string }>;
type Titles = Promise<{ titles: Title[]; statement: string }>;
export const ipregistry = {
  settings: () => http.get<IpSettings>("/ipregistry/settings"),
  records: (): Records => http.get("/ipregistry/records"),
  shared: (): Records => http.get("/ipregistry/records/shared"),
  browse: (q: { q?: string; kind?: string; license?: string; limit?: number; offset?: number }): Records => http.get("/ipregistry/public", q),
  record: (id: string) => http.get<IpRecord>(r(id)),
  create: (body: RecordIn) => http.post<IpRecord>("/ipregistry/records", body),
  edit: (id: string, body: Partial<Pick<RecordIn, "title" | "description" | "license" | "license_text" | "contributors" | "patent_safe" | "acknowledge_disclosure">>) => http.patch<IpRecord>(r(id), body),
  remove: (id: string) => http.del<void>(r(id)),
  addVersion: (id: string, sha256: string, note: string) => http.post<IpRecord>(`${r(id)}/versions`, { sha256, note }),
  confirm: (id: string) => http.post<IpRecord>(`${r(id)}/confirm`),
  leave: (id: string) => http.post<void>(`${r(id)}/leave`),
  setVisibility: (id: string, body: { visibility: Visibility; group_id?: string | null; acknowledge_disclosure?: boolean }) => http.patch<IpRecord>(`${r(id)}/visibility`, body),
  exportRecord: (id: string) => http.get<RecordExport>(`${r(id)}/export`),
};
export const titles = {
  licences: () => http.get<{ licences: Record<string, Licence>; note: string }>("/ipregistry/licences"),
  mine: (): Titles => http.get("/ipregistry/titles"),
  browse: (q: { q?: string; kind?: string; limit?: number; offset?: number }): Titles => http.get("/ipregistry/titles/public", q),
  get: (id: string) => http.get<Title>(t(id)),
  create: (body: TitleIn) => http.post<Title>("/ipregistry/titles", body),
  edit: (id: string, body: { title?: string; visibility?: Visibility; patent_safe?: boolean; acknowledge_disclosure?: boolean }) => http.patch<Title & { change: Change | null }>(t(id), body),
  remove: (id: string) => http.del<void>(t(id)),
  addVersion: (id: string, sha256: string, note: string) => http.post<Title>(`${t(id)}/versions`, { sha256, note }),
  cosign: (id: string) => http.post<Title>(`${t(id)}/cosign`),
  leave: (id: string) => http.post<void>(`${t(id)}/leave`),
  dispute: (id: string, statement: string) => http.post<Title>(`${t(id)}/dispute`, { statement }),
  withdrawDispute: (id: string) => http.post<Title>(`${t(id)}/dispute/withdraw`),
  object: (id: string, statement: string) => http.post<unknown>(`${t(id)}/objections`, { statement }),
  addSource: (id: string, body: { parent_title_id?: string; external?: { name: string; url: string; kind: string }; licence?: string | null; evidence: string[]; consent_ref?: string | null }) => http.post<Edge>(`${t(id)}/derived-from`, body),
  removeSource: (id: string, edge: string) => http.del<void>(`${t(id)}/derived-from/${encodeURIComponent(edge)}`),
  setTerms: (id: string, body: TermsIn) => http.post<{ change: Change | null }>(`${t(id)}/terms`, body),
  history: (id: string) => http.get<{ history: HistoryLine[]; people: Record<string, string> }>(`${t(id)}/history`),
  trail: (id: string) => http.get<{ trail: TrailLine[]; people: Record<string, string>; statement: string }>(`/ipregistry/items/${encodeURIComponent(id)}/trail`),
  trailExport: (id: string) => http.get<Record<string, unknown>>(`/ipregistry/items/${encodeURIComponent(id)}/trail/export`),
  transfer: (id: string, to_user_id: string, share_bps: number, note: string) => http.post<Change>(`${t(id)}/transfers`, { to_user_id, share_bps, note }),
  setOwners: (id: string, owners: OwnerIn[], contributor_ids: string[]) => http.post<Change>(`${t(id)}/owners`, { owners, contributor_ids }),
  changes: (id: string) => http.get<{ changes: Change[] }>(`${t(id)}/changes`),
  myChanges: () => http.get<{ changes: Change[] }>("/ipregistry/changes"),
  /** Agreeing to show a page to everyone needs `acknowledge_disclosure`, 409 without it. */
  agree: (change: string, acknowledge_disclosure?: boolean) => http.post<Change>(`${ch(change)}/agree`, acknowledge_disclosure === undefined ? undefined : { acknowledge_disclosure }),
  refuse: (change: string) => http.post<Change>(`${ch(change)}/refuse`),
};
