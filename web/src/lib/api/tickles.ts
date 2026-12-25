// Matches services/agora/modules/tickles/router.py (API prefix /v1).
import { http } from "./http";

export type TickleKind = "hypothetical" | "worldbuilding" | "scifi_real";
export type TickleVisibility = "public" | "private";
export interface CanonEntry {
  id: string;
  position: number;
  text: string;
  author_id: string | null;
  author_name?: string | null;
  by_agent: boolean;
  parent_canon_id: string | null;
  branch_id: string | null;
  removed: boolean;
  hidden: boolean;
  revision: number;
  history: { revision: number; text: string; created_at: string }[];
  created_at: string;
}
export interface Branch { id: string; name: string; from_canon_id: string }
export interface RealityMeterValue { median: number | null; count: number }
export interface Evidence {
  id: string;
  url: string;
  title: string;
  note: string;
  direction: "toward" | "against";
  added_by: string;
  holds: number;
  weak: number;
  my_verdict: "holds" | "weak" | null;
}
export interface Tickle {
  id: string;
  group_id: string;
  group_name?: string | null;
  title: string;
  premise: string;
  kind: TickleKind;
  visibility: TickleVisibility;
  status: string;
  created_by: string;
  is_member: boolean;
  /** Only on the single-tickle answer. */
  canon?: CanonEntry[];
  canon_total?: number;
  /** Position to ask the next page after, or null when all are here. */
  canon_next?: number | null;
  branches?: Branch[];
  threshold?: number;
  member_count?: number;
  reality_meter?: RealityMeterValue;
  my_rating?: number | null;
  evidence?: Evidence[];
  archived?: boolean;
  can_manage?: boolean;
  can_moderate?: boolean;
}
export interface Proposal {
  id: string;
  text: string;
  /** Fingerprint of the words, sent back with a vote. */
  version: string;
  /** The entry a rewrite or a new branch is about. */
  entry_position: number | null;
  status: "open" | "accepted" | "rejected" | "withdrawn";
  close_reason: "threshold" | "outvoted" | "expired" | "superseded" | "withdrawn" | null;
  by_agent: boolean;
  proposer_name?: string | null;
  parent_canon_id: string | null;
  branch_id: string | null;
  branch_name: string | null;
  replaces_canon_id: string | null;
  yes: number;
  no: number;
  threshold: number;
  member_count: number;
  my_vote: "yes" | "no" | null;
  expires_at: string;
  edited_at: string | null;
  can_vote: boolean;
  mine: boolean;
  can_remove: boolean;
}
export interface TickleIn { group_id: string; title: string; premise: string; kind: TickleKind; visibility: TickleVisibility }
export interface ProposalIn { text: string; parent_canon_id?: string; branch_id?: string; branch_name?: string; replaces_canon_id?: string }
export type Target = "tickle" | "proposal" | "canon" | "evidence";

const e = encodeURIComponent;
export const tickles = {
  list: (q: { group_id?: string; limit?: number; offset?: number } = {}) => http.get<{ items: Tickle[] }>("/tickles", q),
  get: (id: string) => http.get<Tickle>(`/tickles/${e(id)}`),
  create: (b: TickleIn) => http.post<Tickle>("/tickles", b),
  edit: (id: string, b: Partial<{ title: string; premise: string; visibility: TickleVisibility; archived: boolean }>) =>
    http.patch<Tickle>(`/tickles/${e(id)}`, b),
  remove: (id: string) => http.del<void>(`/tickles/${e(id)}`),
  proposals: (id: string, status?: Proposal["status"], offset = 0) =>
    http.get<{ items: Proposal[]; next_offset: number | null }>(`/tickles/${e(id)}/proposals`, { status, offset, limit: 50 }),
  propose: (id: string, b: ProposalIn) => http.post<Proposal>(`/tickles/${e(id)}/proposals`, b),
  editProposal: (pid: string, text: string) => http.put<Proposal>(`/tickles/proposals/${e(pid)}`, { text }),
  withdraw: (pid: string) => http.post<Proposal>(`/tickles/proposals/${e(pid)}/withdraw`),
  vote: (pid: string, vote: "yes" | "no" | "clear", version?: string) => http.post<Proposal>(`/tickles/proposals/${e(pid)}/vote`, { vote, version: version ?? null }),
  canon: (id: string, after: number) => http.get<{ items: CanonEntry[]; total: number; next_after: number | null }>(`/tickles/${e(id)}/canon`, { after }),
  rate: (id: string, score: number) => http.post<{ reality_meter: RealityMeterValue }>(`/tickles/${e(id)}/reality`, { score }),
  addEvidence: (id: string, b: { url: string; title: string; note: string; direction: "toward" | "against" }) =>
    http.post<{ items: Evidence[] }>(`/tickles/${e(id)}/evidence`, b),
  weigh: (eid: string, verdict: "holds" | "weak") => http.post<{ items: Evidence[] }>(`/tickles/evidence/${e(eid)}/verdict`, { verdict }),
  dropEvidence: (eid: string) => http.del<void>(`/tickles/evidence/${e(eid)}`),
  report: (target: Target, target_id: string, reason: string, details: string) =>
    http.post<{ report_id: string }>("/tickles/report", { target, target_id, reason, details }),
  takeDown: (target: Target, target_id: string) => http.post<void>("/tickles/remove", { target, target_id }),
};
