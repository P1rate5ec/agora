// Matches services/agora/modules/handover/router.py ("Unfinished Business").
import { http } from "./http";

export type HandoverStatus = "open" | "review" | "approved" | "declined";
export interface HandoverSummary {
  id: string;
  group_id: string;
  group_name: string;
  title: string;
  status: HandoverStatus;
  progress: { answered: number; total: number };
  filed: boolean;
  updated_at?: string | null;
}
export interface Turn { n: number; q: string; a: string | null; kind: "base" | "followup"; skipped?: boolean }
export interface Handover extends Omit<HandoverSummary, "filed"> {
  current: number | null;
  current_question: string | null;
  saved_answer: string;
  turns: Turn[];
  ai: { allowed: boolean; available: boolean; reason: string | null };
  draft: string | null;
  draft_by_ai: boolean;
  version: number;
  versions: { version: number; source: "ai" | "answers" | "edit"; created_at?: string | null }[];
  filed: { version: number; text: string; at?: string | null } | null;
  ai_note?: string | null;
}
export interface GroupHandover {
  id: string;
  author: string;
  title: string;
  document: string;
  draft_by_ai: boolean;
  approved_at?: string | null;
  can_remove: boolean;
}
export type MatchStatus = "offered" | "interested" | "terms_proposed" | "agreed" | "declined" | "closed" | "ended";
export interface Match { id: string; user_id: string; name: string; status: MatchStatus; terms: string | null }
export interface Project {
  id: string;
  group_id: string;
  title: string;
  summary: string;
  skills: string[];
  credit_offered: string;
  status: "open" | "agreed" | "closed";
  on_board: boolean;
  offered_count: number;
  matches: Match[];
  can_manage: boolean;
  new_offers?: number;
}
export interface Offer {
  id: string;
  status: MatchStatus;
  teaser: string;
  skills: string[];
  credit_offered: string;
  terms: string | null;
  terms_version: number;
  title?: string;
  summary?: string;
  group_name?: string;
  contact?: { user_id: string; display_name: string } | null;
  notice?: string;
}
export interface Listing { id: string; teaser: string; skills: string[]; credit_offered: string; my_status: MatchStatus | null }
export interface ProjectIn {
  title: string;
  summary: string;
  skills: string[];
  credit_offered: string;
  rights_confirmed: boolean;
  on_board: boolean;
}

const e = encodeURIComponent;
const iv = (id: string) => `/handover/interviews/${e(id)}`;
const pr = (id: string) => `/handover/stalled/${e(id)}`;
const gr = (id: string) => `/handover/groups/${e(id)}`;

export const handover = {
  mine: () => http.get<HandoverSummary[]>("/handover/interviews"),
  start: (group_id: string) => http.post<Handover>("/handover/interviews", { group_id }),
  ask: (group_id: string, person_id: string) =>
    http.post<{ requested: boolean; person: string }>("/handover/interviews", { group_id, person_id }),
  get: (id: string) => http.get<Handover>(iv(id)),
  remove: (id: string) => http.del<unknown>(iv(id)),
  setAi: (id: string, use_ai: boolean) => http.put<Handover>(`${iv(id)}/ai`, { use_ai }),
  save: (id: string, turn: number, text: string) => http.put<unknown>(`${iv(id)}/saved`, { turn, text }),
  answer: (id: string, turn: number, text: string) => http.post<Handover>(`${iv(id)}/answer`, { text, turn }),
  skip: (id: string, turn: number) => http.post<Handover>(`${iv(id)}/skip`, { turn }),
  editAnswer: (id: string, n: number, text: string) => http.put<Handover>(`${iv(id)}/turns/${n}`, { text }),
  makeDraft: (id: string) => http.post<Handover>(`${iv(id)}/draft`),
  saveDraft: (id: string, text: string, version: number) => http.put<Handover>(`${iv(id)}/draft`, { text, version }),
  restore: (id: string, version: number) => http.post<Handover>(`${iv(id)}/versions/${version}/restore`),
  decide: (id: string, approve: boolean, version: number) => http.post<Handover>(`${iv(id)}/decide`, { approve, version }),
  groupDocuments: (groupId: string) => http.get<GroupHandover[]>(`${gr(groupId)}/handovers`),
  withdraw: (groupId: string, id: string) => http.del<unknown>(`${gr(groupId)}/handovers/${e(id)}`),
  projects: (groupId: string) => http.get<Project[]>(`${gr(groupId)}/stalled`),
  listProject: (groupId: string, body: ProjectIn) => http.post<Project>(`${gr(groupId)}/stalled`, body),
  match: (pid: string) => http.post<Project>(`${pr(pid)}/match`),
  close: (pid: string) => http.post<Project>(`${pr(pid)}/close`),
  reopen: (pid: string) => http.post<Project>(`${pr(pid)}/reopen`),
  sendTerms: (pid: string, mid: string, terms: string) => http.post<Project>(`${pr(pid)}/matches/${e(mid)}/terms`, { terms }),
  declineMatch: (pid: string, mid: string) => http.post<Project>(`${pr(pid)}/matches/${e(mid)}/decline`),
  board: () => http.get<Listing[]>("/handover/board"),
  offerToFinish: (pid: string) => http.post<Offer>(`/handover/board/${e(pid)}/offer`),
  offers: () => http.get<Offer[]>("/handover/offers"),
  interest: (mid: string, interested: boolean) => http.post<Offer>(`/handover/offers/${e(mid)}/interest`, { interested }),
  accept: (mid: string, accept: boolean, terms_version: number) =>
    http.post<Offer>(`/handover/offers/${e(mid)}/accept`, { accept, terms_version }),
};

/** Save a document to the member's device as a Markdown file. */
export function downloadMarkdown(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "handover"}.md`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
