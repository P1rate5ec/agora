// Matches services/agora/modules/missingpiece/router.py: Missing Piece requests, Opportunities and Replicate This.
import { http } from "./http";

const e = encodeURIComponent;
const B = "/missingpiece";
export const PAGE = 30;

export type Visibility = "targeted" | "board";
export type OfferCode = "acknowledgement" | "coauthorship" | "skill_swap" | "paid";
export type RequestStatus = "open" | "resolved" | "closed" | "expired";
export type MyStatus = "pinged" | "helping" | "declined" | "referred" | "withdrawn";
export type Outcome = "solved" | "partly" | "not_solved";

export interface PieceRequest {
  id: string; author_id: string; author_name?: string | null; title: string; description: string; skills: string[]; field: string;
  offers: OfferCode[]; visibility: Visibility; status: RequestStatus; created_at: string; mine: boolean;
  group_name?: string | null;
  // Mine only.
  group_id?: string | null; helper_id?: string | null; helper_name?: string | null; outcome?: Outcome | null;
  resolution_note?: string; closed_at?: string | null; asked?: number; helping?: number; declined?: number;
  // When I was asked, or offered to help.
  my_status?: MyStatus | null; why?: string; my_note?: string; source?: "match" | "referral" | "board";
  referred_by_name?: string | null; asked_at?: string;
}
export interface PieceIn {
  title: string; description: string; skills: string[]; field: string; offers: OfferCode[]; visibility: Visibility; group_id: string | null;
}
export interface Helper {
  reply_id: string; user_id: string; display_name: string; note: string; why: string; source: "match" | "referral" | "board";
  referred_by_name?: string | null; responded_at: string | null; connection: "connected" | "pending" | "none";
}
export interface PieceSettings { pings_enabled: boolean; weekly_limit: number; asked_this_week: number; paid_available: boolean }

export const missingpiece = {
  create: (body: PieceIn) => http.post<PieceRequest>(`${B}/requests`, body),
  mine: (offset = 0) => http.get<PieceRequest[]>(`${B}/requests/mine`, { limit: PAGE, offset }),
  inbox: (offset = 0) => http.get<PieceRequest[]>(`${B}/inbox`, { limit: PAGE, offset }),
  board: (offset = 0) => http.get<PieceRequest[]>(`${B}/board`, { limit: PAGE, offset }),
  get: (id: string) => http.get<PieceRequest>(`${B}/requests/${e(id)}`),
  respond: (id: string, response: "help" | "decline", note = "") => http.post<{ status: MyStatus }>(`${B}/requests/${e(id)}/respond`, { response, note }),
  refer: (id: string, userId: string) => http.post<unknown>(`${B}/requests/${e(id)}/refer`, { user_id: userId }),
  helpers: (id: string) => http.get<Helper[]>(`${B}/requests/${e(id)}/helpers`),
  /** The suggested first words; nothing is sent. */
  connectDraft: (id: string, userId: string) => http.get<{ message: string }>(`${B}/requests/${e(id)}/helpers/${e(userId)}/connect`),
  connect: (id: string, userId: string, note: string) => http.post<unknown>(`${B}/requests/${e(id)}/helpers/${e(userId)}/connect`, { note }),
  invite: (id: string, userId: string, groupId: string) =>
    http.post<{ status: "invited" }>(`${B}/requests/${e(id)}/helpers/${e(userId)}/invite`, { group_id: groupId }),
  close: (id: string, body: { helper_id: string | null; outcome: Outcome | null; note: string }) => http.post<unknown>(`${B}/requests/${e(id)}/close`, body),
  settings: () => http.get<PieceSettings>(`${B}/settings`),
  setPings: (on: boolean) => http.put<PieceSettings>(`${B}/settings`, { pings_enabled: on }),
};

// ---- Opportunities -------------------------------------------------------------------------
export type OppKind = "grant" | "conference" | "postdoc" | "job";
export interface Opportunity {
  id: string; kind: OppKind; title: string; description: string; fields: string[]; deadline: string | null; url: string; status: string;
  poster_id: string; poster_name?: string | null; mine: boolean; created_at: string;
  /** Mine only: still open (not closed, deadline not passed). */
  open?: boolean;
}
export interface OpportunityIn { kind: OppKind; title: string; description: string; fields: string[]; deadline: string | null; url: string }
export interface TeamMatch { user_id: string; display_name: string; score: number; why: string }
export interface TeamInvite {
  invite_id: string; opportunity_title: string; opportunity_kind: OppKind | null; deadline: string | null; url: string;
  group_id: string; inviter_id: string; inviter_name: string; status: string; created_at: string;
}
/** People asked in private for one call: a count, and only those who said they are interested. */
export interface TeamAsks {
  opportunity_id: string; asked: number; interested: { user_id: string; display_name: string; why: string; invited: boolean }[];
  can_ask: boolean; next_ask_at: string | null;
  /** The team I already made for this call and still run. */
  team: { group_id: string; name: string } | null;
}
export interface SentAsk extends TeamAsks { opportunity: Opportunity }
/** Someone looks for a team and my work fits. They do not know I was asked. */
export interface TeamAsk {
  ask_id: string; asker_id: string; asker_name: string; why: string; status: "asked" | "interested"; created_at: string;
  opportunity: Pick<Opportunity, "id" | "kind" | "title" | "description" | "fields" | "deadline" | "url">;
}
export interface Team {
  group_id: string; name: string; opportunity_title: string; created_at: string;
  people: { user_id: string; display_name: string; status: "invited" | "accepted" | "declined" }[];
}

export const opportunities = {
  list: (offset = 0) => http.get<Opportunity[]>(`${B}/opportunities`, { limit: PAGE, offset }),
  mine: (offset = 0) => http.get<Opportunity[]>(`${B}/opportunities/mine`, { limit: PAGE, offset }),
  create: (body: OpportunityIn) => http.post<Opportunity>(`${B}/opportunities`, body),
  close: (id: string) => http.post<unknown>(`${B}/opportunities/${e(id)}/close`),
  matches: (id: string) => http.get<TeamMatch[]>(`${B}/opportunities/${e(id)}/matches`),
  team: (id: string, userIds: string[], name: string, groupId: string | null = null) =>
    http.post<{ group_id: string }>(`${B}/opportunities/${e(id)}/team`, { user_ids: userIds, name, group_id: groupId }),
  asks: (id: string) => http.get<TeamAsks>(`${B}/opportunities/${e(id)}/ask`),
  ask: (id: string) => http.post<TeamAsks>(`${B}/opportunities/${e(id)}/ask`),
  asksSent: () => http.get<SentAsk[]>(`${B}/team-asks/sent`),
  asksReceived: () => http.get<TeamAsk[]>(`${B}/team-asks`),
  answerAsk: (id: string, interested: boolean) => http.post<{ status: string }>(`${B}/team-asks/${e(id)}/answer`, { interested }),
  invites: () => http.get<TeamInvite[]>(`${B}/team-invites`),
  answer: (id: string, accept: boolean) => http.post<{ status: string; group_id: string | null }>(`${B}/team-invites/${e(id)}/answer`, { accept }),
  teams: () => http.get<Team[]>(`${B}/teams`),
};

// ---- Replicate This ------------------------------------------------------------------------
export type SubjectKind = "paper" | "post" | "registry";
export type ReplicationOutcome = "replicated" | "partially" | "not_replicated";
export interface Replication {
  id: string; subject_kind: SubjectKind; subject_id: string; owner_id: string; owner_name: string; title: string; description: string;
  code_url: string; data_url: string; required_agreeing: number; status: "open" | "closed"; badges: string[]; agreeing: number;
  mine: boolean; reported_by_me: boolean; created_at: string;
}
export interface ReplicationResult {
  id: string; user_id: string; display_name: string; outcome: ReplicationOutcome; report: string; artifact_hashes: string[];
  owner_response: string; independent: boolean; created_at: string;
}
/** The list carries how many results there are; the detail carries the results themselves. */
export type ReplicationRow = Replication & { results: number };
export type ReplicationDetail = Replication & { results: ReplicationResult[] };
export interface ReplicationIn {
  subject_kind: SubjectKind; subject_id: string; title: string; description: string; code_url: string; data_url: string; required_agreeing: number;
}

export const replications = {
  list: (offset = 0) => http.get<ReplicationRow[]>(`${B}/replications`, { limit: PAGE, offset }),
  mine: (offset = 0) => http.get<ReplicationRow[]>(`${B}/replications`, { mine: true, limit: PAGE, offset }),
  get: (id: string) => http.get<ReplicationDetail>(`${B}/replications/${e(id)}`),
  create: (body: ReplicationIn) => http.post<ReplicationRow>(`${B}/replications`, body),
  report: (id: string, body: { outcome: ReplicationOutcome; report: string; artifact_hashes: string[] }) =>
    http.post<unknown>(`${B}/replications/${e(id)}/results`, body),
  respond: (resultId: string, response: string) => http.post<unknown>(`${B}/replications/results/${e(resultId)}/respond`, { response }),
  close: (id: string) => http.post<unknown>(`${B}/replications/${e(id)}/close`),
};
