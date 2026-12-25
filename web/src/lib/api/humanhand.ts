// Matches services/agora/modules/humanhand/router.py. People and evidence are chosen by name; ids stay inside.
import { http } from "./http";

export interface Evidence { type: string; ref?: string; sha256?: string | null; label?: string; private?: boolean }
export interface Contribution {
  id: string; category: string; category_label: string; name: string; happened_at: string; summary: string;
  evidence: Evidence[]; state: "confirmed" | "waiting" | "disputed"; dispute_note: string; is_me: boolean; added_by_me: boolean;
}
export interface AiUse { id: string; agent_or_model: string; tasks: string[]; source: string }
export interface HumanRecord {
  id: string; title: string; item: { id: string; title: string } | null; group_id: string | null; group_name: string | null;
  created_by_name: string; status: "draft" | "sealed"; sealed_at: string | null; record_sha256: string | null; has_seal: boolean;
  version: number; previous_id: string | null; newer_id: string | null; can_edit: boolean; is_creator: boolean;
  blockers: string[]; can_import_ai: boolean; human_contributions: Contribution[]; ai_involvement: AiUse[]; statement: string;
}
export interface Person { id: string; name: string }
export interface Pickables {
  groups: { id: string; name: string; members: Person[] }[];
  connections: Person[];
  titles: { id: string; title: string }[];
  seals: { id: string; kind: string; sealed_at: string }[];
}
export interface Categories { categories: Record<string, string>; statement: string }
export interface Lookup { known: boolean; signature_ok: boolean; superseded: boolean; sealed_at: string | null }
export interface ContributionInput { category: string; user_id?: string; happened_at: string; summary: string; evidence: Evidence[] }

const R = "/humanhand/records";
const rec = (id: string) => `${R}/${encodeURIComponent(id)}`;
const entry = (id: string) => `/humanhand/entries/${encodeURIComponent(id)}`;

export const humanhand = {
  categories: () => http.get<Categories>("/humanhand/categories"),
  pickables: () => http.get<Pickables>("/humanhand/pickables"),
  list: async () => (await http.get<{ records: HumanRecord[] }>(R)).records,
  get: (id: string) => http.get<HumanRecord>(rec(id)),
  create: (b: { title: string; group_id?: string; item_id?: string }) => http.post<HumanRecord>(R, b),
  remove: (id: string) => http.del<unknown>(rec(id)),
  addContribution: (id: string, b: ContributionInput) => http.post<Contribution>(`${rec(id)}/entries`, b),
  removeContribution: (id: string, entryId: string) => http.del<unknown>(`${rec(id)}/entries/${encodeURIComponent(entryId)}`),
  confirm: (entryId: string) => http.post<Contribution>(`${entry(entryId)}/confirm`),
  dispute: (entryId: string, reason: string) => http.post<Contribution>(`${entry(entryId)}/dispute`, { reason }),
  addAiUse: (id: string, b: { agent_or_model: string; tasks: string[] }) => http.post<AiUse>(`${rec(id)}/ai-uses`, b),
  removeAiUse: (id: string, useId: string) => http.del<unknown>(`${rec(id)}/ai-uses/${encodeURIComponent(useId)}`),
  importAiUses: (id: string) => http.post<{ imported: AiUse[] }>(`${rec(id)}/ai-uses/import`),
  seal: (id: string) => http.post<HumanRecord>(`${rec(id)}/seal`),
  amend: (id: string) => http.post<HumanRecord>(`${rec(id)}/amend`),
  exportRecord: (id: string) => http.get<Record<string, unknown>>(`${rec(id)}/export/record`),
  exportPage: (id: string) => http.get<{ filename: string; html: string }>(`${rec(id)}/export/page`),
  journal: (id: string) => http.get<{ statement_text: string; note: string }>(`${rec(id)}/export/journal`),
  inventorship: (id: string) => http.get<Record<string, unknown>>(`${rec(id)}/export/inventorship`),
  lookup: (content_sha256: string, signature: string) => http.post<Lookup>("/humanhand/verify", { content_sha256, signature }),
};

export const CAUTION = "Evidence only. Not legal advice, not a patent and not a copyright registration. Who counts as an inventor or author is decided by a patent professional, a court or a journal, not by Agora. A record may be disclosed in legal proceedings.";
