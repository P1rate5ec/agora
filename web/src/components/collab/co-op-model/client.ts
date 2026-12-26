// Matches services/agora/modules/coopmodel/router.py.
import { http } from "@/lib/api/http";

const enc = encodeURIComponent;

export type Basis = "equal" | "contribution";
export type Licence = "custom" | "CC-BY-4.0" | "CC0-1.0" | "MIT" | "Apache-2.0";
export type PlaceKind = "workspace" | "neutral_ground" | "ftlab";
export interface Rulebook {
  voting_weights: Basis;
  ownership_basis: Basis;
  exit: { notice_days: number; data_policy: "exclude_from_future" | "purge_request"; retain_released_shares: boolean };
  licence: Licence;
  licence_text: string;
  revenue_split_bps: { reserve: number };
}
export interface CoopSummary {
  id: string; name: string; purpose: string; base_model: string; rulebook: Rulebook; rulebook_version: number;
  status: "active" | "closed"; training_location: { kind: PlaceKind; ref?: string }; statement: string;
}
export interface MyCoop extends CoopSummary { members: { group_id: string; status: string }[]; can_open: boolean }
export interface CoopMember {
  group_id: string; group_name: string; status: "active" | "left"; representative: string | null; units: number; leaving_at: string | null;
}
export interface MySeat { group_id: string; group_name: string; is_representative: boolean; is_admin: boolean; seat_empty: boolean }
export type TodoKind = "representative" | "vote" | "check_data" | "check_model" | "record_result" | "decide_application" | "delete_copies";
export interface Coop extends CoopSummary {
  council_group_id: string; members: CoopMember[]; my_groups: MySeat[]; todo: { kind: TodoKind; id: string }[];
}
export interface Invitation {
  id: string; expires_at: string; invited_by: string; coop: CoopSummary & { member_count: number; public_members: string[] };
}
export interface SentInvite { id: string; user_id: string; name: string; expires_at: string }
export interface Application { member_id: string; group_id: string; group_name: string; representative: string; vote_open: boolean }
export interface MyApplication {
  member_id: string; group_id: string; group_name: string; status: "pending" | "declined"; coop_id: string; coop_name: string;
}
export interface FormerShare {
  coop_id: string; coop_name: string; group_id: string; group_name: string; left_at: string | null;
  versions: { id: string; version: number; sha256: string; status: string; share_bps: number }[];
  income: { period: string; currency: string; amount_minor: number }[];
  copies: { answered: number; waiting: number }[];
}
export type Action = "admit_member" | "start_round" | "release_model" | "license_outsider" | "end_license" | "distribute_revenue"
  | "change_rulebook" | "dissolve";
export type Choice = "yes" | "no" | "abstain";
export interface Decision {
  id: string; proposal_id: string; action: Action; title: string; payload: Record<string, unknown>; group_id: string;
  status: "open" | "applied" | "not_applied" | "rejected" | "withdrawn"; outcome: string; closes_at: string | null; created_at: string;
  my_vote: Choice | null; can_vote: boolean; needs_every_group: boolean; contribution_ids: string[];
  tally: { yes: number | null; no: number | null; abstain: number | null; eligible: number | null } | null;
}
export type PersonalData = "no" | "yes" | "unsure";
export interface Descriptor { rights: string; description?: string; format?: string; unit?: string; licence?: string; personal_data?: PersonalData }
export interface DataEntry {
  id: string; group_id: string; name: string; descriptor: Descriptor; sha256: string; weight: number;
  status: "pending" | "active" | "rejected" | "withdrawn"; checked_by_group: string | null; note: string; created_at: string;
}
export interface DataIn { group_id: string; name: string; descriptor: Descriptor; sha256: string; weight: number }
export interface DeleteRequest {
  id: string; group_id: string; group_name: string; items: { name: string; sha256: string }[]; waiting: string[]; confirmed: Record<string, unknown>;
}
export interface Place { kind: PlaceKind; ready: boolean; reason: string; simulated: boolean }
export interface RoundChange { event: string; group_id?: string; name?: string; reason?: string; after_training?: boolean }
export interface Round {
  id: string; number: number; status: "planned" | "reported" | "done" | "cancelled";
  location: { kind: PlaceKind; host_group_id?: string; simulated?: boolean };
  weights: Record<string, number>; contribution_ids: string[]; changes: RoundChange[]; opened_by_group: string;
  reported_sha256: string | null; reported_group_id: string | null; note: string; created_at: string;
  /** Where it runs: for a Neutral Ground round the room. */
  job_ref?: string | null;
}
export interface Version {
  id: string; version: number; sha256: string; status: "trained" | "released" | "withdrawn"; shares_bps: Record<string, number>;
  shares_total_bps: number; round_id: string; ip_record_id: string | null; licence: string; terms: { licence_text?: string };
  evidence: { kind?: "second_group" | "single_group" | "neutral_ground" | "ftlab"; simulated?: boolean }; created_at: string;
}
export interface GrantedLicence { id: string; version_id: string; licensee: string; terms: string; ended: boolean; created_at: string }
export interface SplitLine { group_id: string; share_bps: number; amount_minor: number }
export interface Preview { reserve_minor: number; lines: SplitLine[] }
export interface Statement extends Preview { id: string; version_id: string; period: string; amount_minor: number; currency: string; created_at: string }
export interface LabJob { id: string; group_id: string; status: string; goal?: string; base_model?: string }

const c = (id: string) => `/coopmodel/coops/${enc(id)}`;

export const coops = {
  mine: () => http.get<MyCoop[]>("/coopmodel/coops/mine"),
  get: (id: string) => http.get<Coop>(c(id)),
  found: (b: { group_id: string; name: string; purpose: string; base_model: string; rulebook: Rulebook; training_location: { kind: PlaceKind } }) =>
    http.post<Coop>("/coopmodel/coops", b),
  leave: (id: string, group_id: string) => http.post<{ left: string | null; leaving_at: string; notice_days: number }>(`${c(id)}/leave`, { group_id }),
  stay: (id: string, group_id: string) => http.post<unknown>(`${c(id)}/stay`, { group_id }),
  setRepresentative: (id: string, group_id: string, user_id: string) => http.post<unknown>(`${c(id)}/representative`, { group_id, user_id }),
  formerShares: () => http.get<FormerShare[]>("/coopmodel/shares/mine"),

  invitations: () => http.get<Invitation[]>("/coopmodel/invites/mine"),
  invites: (id: string) => http.get<SentInvite[]>(`${c(id)}/invites`),
  invite: (id: string, user_id: string) => http.post<unknown>(`${c(id)}/invites`, { user_id }),
  endInvite: (inviteId: string) => http.post<unknown>(`/coopmodel/invites/${enc(inviteId)}/end`),
  applications: (id: string) => http.get<Application[]>(`${c(id)}/applications`),
  myApplications: () => http.get<MyApplication[]>("/coopmodel/applications/mine"),
  apply: (id: string, group_id: string, rulebook_version: number) => http.post<unknown>(`${c(id)}/applications`, { group_id, rulebook_version }),
  withdrawApplication: (memberId: string) => http.post<unknown>(`/coopmodel/applications/${enc(memberId)}/withdraw`),

  decisions: (id: string) => http.get<Decision[]>(`${c(id)}/decisions`),
  propose: (id: string, action: Action, payload: Record<string, unknown> = {}) => http.post<unknown>(`${c(id)}/proposals`, { action, payload }),
  vote: (proposalId: string, choice: Choice) => http.post<unknown>(`/governance/proposals/${enc(proposalId)}/vote`, { choice }),
  takeBack: (id: string, decisionId: string) => http.post<unknown>(`${c(id)}/decisions/${enc(decisionId)}/withdraw`),

  data: (id: string) => http.get<DataEntry[]>(`${c(id)}/contributions`),
  addData: (id: string, b: DataIn) => http.post<DataEntry>(`${c(id)}/contributions`, b),
  checkData: (entryId: string, accept: boolean, note = "") => http.post<unknown>(`/coopmodel/contributions/${enc(entryId)}/check`, { accept, note }),
  withdrawData: (entryId: string) => http.post<unknown>(`/coopmodel/contributions/${enc(entryId)}/withdraw`),
  deleteRequests: (id: string) => http.get<DeleteRequest[]>(`${c(id)}/purges`),
  confirmDeleted: (requestId: string) => http.post<unknown>(`/coopmodel/purges/${enc(requestId)}/confirm`),

  places: (id: string) => http.get<Place[]>(`${c(id)}/locations`),
  labJobs: () => http.get<LabJob[]>("/ftlabs/engagements"),
  rounds: (id: string) => http.get<Round[]>(`${c(id)}/rounds`),
  recordResult: (roundId: string, model_sha256: string, note: string) =>
    http.post<{ round: Round; version: Version | null }>(`/coopmodel/rounds/${enc(roundId)}/complete`, { model_sha256, note }),
  confirmResult: (roundId: string, model_sha256: string) => http.post<unknown>(`/coopmodel/rounds/${enc(roundId)}/confirm`, { model_sha256 }),
  sendBack: (roundId: string, reason: string) => http.post<unknown>(`/coopmodel/rounds/${enc(roundId)}/reopen`, { reason }),
  cancelRound: (roundId: string, reason: string) => http.post<unknown>(`/coopmodel/rounds/${enc(roundId)}/cancel`, { reason }),

  versions: (id: string) => http.get<Version[]>(`${c(id)}/versions`),
  register: (versionId: string) => http.post<unknown>(`/coopmodel/versions/${enc(versionId)}/register`),
  licences: (id: string) => http.get<GrantedLicence[]>(`${c(id)}/licenses`),
  previewSplit: (id: string, version_id: string, amount_minor: number) =>
    http.post<Preview>(`${c(id)}/revenue/preview`, { version_id, amount_minor }),
  statements: (id: string) => http.get<Statement[]>(`${c(id)}/statements`),
};
