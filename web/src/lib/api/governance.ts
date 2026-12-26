// Matches services/agora/modules/governance/router.py.
import { http } from "./http";

export type Template = "standard" | "small_team" | "open_community";
export interface Rules { quorum: number; threshold: "simple" | "two_thirds" | "unanimous"; duration_hours: number; membership?: string; voting?: string; credit?: string; money?: string }
export interface Charter { group_id: string; version: number; template: string; rules: Rules; adopted: boolean; adopted_by?: string }
export type Choice = "yes" | "no" | "abstain";
export interface Tally { yes: number; no: number; abstain: number; eligible: number; voted: number; quorum_met: boolean; passed: boolean }
export interface Proposal {
  id: string; group_id: string; proposer_id: string; action: string; payload: Record<string, unknown>; title: string;
  status: "open" | "passed" | "failed" | "no_quorum" | "cancelled"; rules: Partial<Rules>; closes_at: string;
  result?: Tally | null; handler_result?: Record<string, unknown> | null; my_vote?: Choice | null;
}
export type DisputeKind = "contribution" | "authorship" | "agreement" | "conduct" | "other";
export interface GovDispute {
  id: string; subject_kind: string; subject_id: string; parties: string[]; statement: string; step: number;
  status: "group_vote" | "awaiting_mediator" | "mediation" | "resolved" | "unresolved" | "arbitration_referred";
  money: boolean; group_id: string | null; proposal_id: string | null; mediator_assigned: boolean; resolution: string | null;
  responses: Record<string, "accept" | "reject">; outcome: string | null; you_mediate: boolean;
}
export interface MediatorNote { id: string; note: string; created_at: string }

const e = encodeURIComponent;
export const governance = {
  charter: (g: string) => http.get<Charter>(`/governance/groups/${e(g)}/charter`),
  adopt: (g: string, template: Template) => http.post<Charter>(`/governance/groups/${e(g)}/charter`, { template }),
  proposals: (g: string) => http.get<Proposal[]>(`/governance/groups/${e(g)}/proposals`),
  propose: (g: string, body: { action: string; title: string; payload: Record<string, unknown> }) =>
    http.post<Proposal>(`/governance/groups/${e(g)}/proposals`, body),
  vote: (id: string, choice: Choice) => http.post<{ choice: Choice }>(`/governance/proposals/${e(id)}/vote`, { choice }),
  disputes: () => http.get<GovDispute[]>("/governance/disputes"),
  openDispute: (body: { subject_kind: string; subject_id: string; parties: string[]; statement: string; group_id: string }) =>
    http.post<GovDispute>("/governance/disputes", body),
  respond: (id: string, accept: boolean) => http.post<GovDispute>(`/governance/disputes/${e(id)}/respond`, { accept }),
  proposeResolution: (id: string, resolution: string) => http.post<GovDispute>(`/governance/disputes/${e(id)}/resolution`, { resolution }),
  notes: (id: string) => http.get<MediatorNote[]>(`/governance/disputes/${e(id)}/notes`),
  addNote: (id: string, note: string) => http.post<unknown>(`/governance/disputes/${e(id)}/notes`, { note }),
  volunteer: (active: boolean) => http.put<{ user_id: string; active: boolean }>("/governance/mediators/me", { active, note: "" }),
};
