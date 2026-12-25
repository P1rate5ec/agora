// Matches the Tickles backend router (API prefix /v1). Idea Market: ./ideamarket.
import { http } from "./http";

export type TickleKind = "hypothetical" | "worldbuilding" | "scifi_real";
export type TickleVisibility = "public" | "private";
export interface CanonEntry {
  id: string;
  position: number;
  text: string;
  author_id: string;
  by_agent: boolean;
  proposal_id: string | null;
  parent_canon_id: string | null;
  status: string;
  created_at: string;
}
export interface RealityMeterValue { median: number | null; count: number }
export interface Tickle {
  id: string;
  group_id: string;
  title: string;
  premise: string;
  kind: TickleKind;
  visibility: TickleVisibility;
  status?: string;
  created_by?: string;
  created_at?: string;
  is_member?: boolean;
  /** Only on GET /tickles/{id} and POST /tickles. */
  canon?: CanonEntry[];
  threshold?: number;
  member_count?: number;
  reality_meter?: RealityMeterValue;
}
export interface TickleIn { group_id: string; title: string; premise: string; kind: TickleKind; visibility: TickleVisibility }
export interface Proposal {
  id: string;
  tickle_id?: string;
  proposer_id?: string;
  text: string;
  status: "open" | "accepted" | "rejected";
  close_reason?: "outvoted" | "expired" | null;
  yes: number;
  no: number;
  threshold?: number;
  member_count?: number;
  my_vote?: "yes" | "no" | null;
  canon_id?: string | null;
  by_agent?: boolean;
  parent_canon_id?: string | null;
  created_at?: string;
  expires_at?: string | null;
  closed_at?: string | null;
}

const e = encodeURIComponent;

export const tickles = {
  list: (q: { group_id?: string; visibility?: string } = {}) => http.get<{ items: Tickle[] }>("/tickles", q),
  get: (id: string) => http.get<Tickle>(`/tickles/${e(id)}`),
  create: (b: TickleIn) => http.post<Tickle>("/tickles", b),
  proposals: (id: string, status?: string) => http.get<{ items: Proposal[] }>(`/tickles/${e(id)}/proposals`, { status }),
  propose: (id: string, text: string, parent_canon_id?: string) =>
    http.post<Proposal>(`/tickles/${e(id)}/proposals`, { text, ...(parent_canon_id ? { parent_canon_id } : {}) }),
  vote: (pid: string, vote: "yes" | "no") => http.post<Proposal>(`/tickles/proposals/${e(pid)}/vote`, { vote }),
  reality: (id: string, score: number) => http.post<{ tickle_id: string; reality_meter: RealityMeterValue }>(`/tickles/${e(id)}/reality`, { score }),
};

/** True for 403/404 style responses that mean the feature is off or not available to this user. */
export function notEnabled(err: string | null): boolean {
  return !!err && /feature not enabled|not found|forbidden|403|404/i.test(err);
}
