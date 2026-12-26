// Matches services/agora/modules/rulebooks/router.py (plus the governance vote and the ledger's project names).
import { http } from "@/lib/api/http";

const enc = encodeURIComponent;

export type TemplateKey = "equal" | "by_contribution" | "lab_owned" | "funder_first";
export interface Params {
  objection_days?: number;
  exit_rule?: "keep_existing" | "existing_only";
  notice?: string;
  kind_weights?: Record<string, number>;
  lab_name?: string;
  funder_name?: string;
  funder_bps?: number;
}
export interface Ack { id: string; office: string; statement: string; acknowledged_on: string; added_by_name: string; label: string }
export interface Version {
  id: string; version: number; template: TemplateKey; template_name: string; params: Params;
  status: "proposed" | "active" | "superseded" | "rejected" | "withdrawn" | "outdated" | "not_applied";
  proposal_id: string | null; proposed_by_name: string; created_at: string; can_withdraw: boolean; acknowledgements: Ack[];
}
export interface Overview {
  active: Version | null; pending: Version | null; history: Version[]; total: number; page_size: number;
  my_role: "admin" | "member"; statement: string;
}
export interface Share { user_id: string | null; name: string; share_bps: number }
export interface Owners { owners: Share[]; contributors: { user_id: string; name: string }[]; notes: string[] }
export interface Preview { current: Owners | null; proposed: Owners | null }
export interface RuledTitle {
  id: string; title: string; item_kind: string; status: "asserted" | "confirmed" | "disputed"; created_by_name: string;
  version: number | null; objection_until: string | null; window_open: boolean; dispute_id: string | null;
  owners: Share[]; awaiting_cosign: string[]; contributors: string[]; my_objection: boolean;
  objections: { id: string; name: string; mine: boolean; reason: string; at: string; withdrawn: boolean }[];
}
export interface TitlePage { available: boolean; items: RuledTitle[]; total: number; page_size: number }
export interface Vote { status: string; closes_at: string; my_vote: "yes" | "no" | "abstain" | null }

const base = (gid: string) => `/rulebooks/groups/${enc(gid)}`;

export const rulebooks = {
  overview: (gid: string, offset = 0) => http.get<Overview>(offset ? `${base(gid)}?offset=${offset}` : base(gid)),
  preview: (gid: string, template: TemplateKey, params: Params, subjectId: string) =>
    http.post<Preview>(`${base(gid)}/preview`, { template, params, subject_id: subjectId || null }),
  propose: (gid: string, template: TemplateKey, params: Params) => http.post<unknown>(`${base(gid)}/propose`, { template, params }),
  withdraw: (gid: string, rid: string) => http.post<unknown>(`${base(gid)}/rulebooks/${enc(rid)}/withdraw`),
  titles: (gid: string, offset = 0) => http.get<TitlePage>(offset ? `${base(gid)}/titles?offset=${offset}` : `${base(gid)}/titles`),
  object: (titleId: string, reason: string) => http.post<{ dispute_opened: boolean }>(`/rulebooks/titles/${enc(titleId)}/object`, { reason }),
  withdrawObjection: (titleId: string) => http.del<unknown>(`/rulebooks/titles/${enc(titleId)}/object`),
  addAck: (gid: string, rid: string, body: { office: string; statement: string; acknowledged_on: string }) =>
    http.post<unknown>(`${base(gid)}/rulebooks/${enc(rid)}/acknowledgements`, body),
  removeAck: (gid: string, id: string) => http.del<unknown>(`${base(gid)}/acknowledgements/${enc(id)}`),
  vote: (proposalId: string) => http.get<Vote>(`/governance/proposals/${enc(proposalId)}`),
  castVote: (proposalId: string, choice: "yes" | "no" | "abstain") => http.post<unknown>(`/governance/proposals/${enc(proposalId)}/vote`, { choice }),
  /** Project names the group has logged work under. Empty when the contribution ledger is not available. */
  projects: async (gid: string): Promise<string[]> => {
    try {
      const rows = await http.get<{ subject_id: string }[]>(`/ledger/groups/${enc(gid)}/contributions`);
      return [...new Set(rows.map((r) => r.subject_id))].sort();
    } catch {
      return [];
    }
  },
};
