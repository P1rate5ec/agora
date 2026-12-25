// Matches services/agora/modules/frontdesk/router.py. The public desk page is read server-side (no auth).
import { config } from "@/lib/config";
import { ApiError, errorMessage, http, isMock, request } from "./http";
import { account } from "./account";
import type { ReportReason } from "./moderation";

const e = encodeURIComponent;

/** What anyone may see of a desk (service.public_head). */
export interface DeskHead {
  slug: string;
  title: string;
  authors?: string[] | string;
  year?: number | null;
  doi?: string | null;
  arxiv_id?: string | null;
  url?: string | null;
  status?: DeskStatus;
  desk_owner?: { display_name: string | null; verified?: boolean } | null;
  verified_author?: boolean;
  /** true: an AI may answer first. false: only people answer. */
  ai_answers?: boolean;
  ai_label?: string;
  allow_anonymous?: boolean;
  accepting_questions?: boolean;
  away?: boolean;
  away_message?: string | null;
}
export interface Published { id: string; question: string; answer: string | null; answered_by: string | null; label: string; asked?: number }
export interface PublicDesk extends DeskHead {
  abstract?: string | null;
  note_count?: number;
  top_questions?: Published[];
  join?: { message: string; path: string };
}

export type DeskStatus = "active" | "pending_verification" | "taken_down" | "superseded";
export type Role = "owner" | "helper" | "invited" | "";
export interface Helper { user_id: string; display_name: string; accepted: boolean }
/** A desk as its staff see it (service.desk_views). An invited helper gets the paper and `role` only. */
export interface Desk extends DeskHead {
  id: string;
  owner_id: string;
  status: DeskStatus;
  role: Role;
  /** An AI model is available on this server. */
  ai_ready: boolean;
  ai_answers_wanted?: boolean;
  approve_first?: number;
  approved_count?: number;
  digest?: "instant" | "daily";
  waiting?: number;
  staff?: Helper[];
}
export interface DeskSettings { away?: boolean; away_message?: string; digest?: "instant" | "daily"; ai_answers?: boolean; approve_first?: number; allow_anonymous?: boolean }

export type NoteKind = "protocol" | "reagent" | "instrument" | "parameter" | "pitfall" | "code_data" | "faq" | "other";
export interface Note { id: string; title: string; body: string; kind: NoteKind; quotable: boolean; source_question_id: string | null; updated_at: string | null }
export type NoteInput = Pick<Note, "title" | "body" | "kind" | "quotable">;

export type QuestionStatus = "escalated" | "resolved" | "answered" | "dismissed" | "hidden";
export interface DeskQuestion {
  id: string; text: string; status: QuestionStatus; answer: string; answered_by: "desk" | "approved" | "assisted" | "author" | "" | null;
  /** The reader was told that an AI may see this question. */
  ai_ok?: boolean;
  draft_answer: string; escalation_reason: string; sources: { ref: string; title: string; quotable: boolean }[];
  ask_count: number; published: boolean; asker_is_member: boolean; asker_ignored: boolean;
  created_at: string | null; answered_at: string | null; repeats_private_note?: boolean;
}
export interface AnswerInput { text: string; save_as_note?: boolean; note_title?: string; quotable?: boolean; publish?: boolean; replace?: boolean; from_draft?: boolean }
export interface DeskStats {
  asked: number; answered_by_desk: number; approved: number; escalated: number; waiting_for_author: number;
  answered_by_author: number; published: number; top_unanswered_themes: { term: string; count: number }[];
}
export interface Preview { answered: boolean; answer: string; reason: string; confidence: string; sources: string[] }

/** A reader's own question (asking.asker_view). */
export interface AskResult {
  question_id: string;
  question?: string;
  status: string;
  answered: boolean;
  answer: string;
  answered_by: string | null;
  label: string;
  message: string;
  citations?: { ref: string; title: string; excerpt: string }[];
  asked_at?: string | null;
  asker_token?: string;
  similar?: Published[];
}
export interface AskedItem extends AskResult { slug: string; title: string }

export const MOCK_DESK: PublicDesk = {
  slug: "soil-fungi-2026", title: "Soil fungi route nitrogen to seedlings", authors: ["Ada Lovelace", "Grace Hopper"], year: 2026,
  doi: "10.1234/example.2026", abstract: "We show that mycorrhizal networks preferentially route nitrogen to shaded seedlings.",
  desk_owner: { display_name: "Ada Lovelace", verified: true }, ai_label: "Answered by the desk (AI). May be wrong.", accepting_questions: true,
  ai_answers: false, allow_anonymous: true,
  away: false, top_questions: [{ id: "q1", question: "Was nitrogen labelled with 15N?", answer: "Yes, 15N-ammonium in all plots.", answered_by: "author", label: "Answered by the author" }],
  join: { message: "Ask this paper's desk anything, or open one for your own papers: join Agora.", path: "/join" },
};

export function deskOwner(d: DeskHead): { name: string | null; verified: boolean } {
  return { name: d.desk_owner?.display_name ?? null, verified: Boolean(d.desk_owner?.verified ?? d.verified_author) };
}

export function publicDeskPath(slug: string): string {
  return `/frontdesk/public/${e(slug)}`;
}

/** A public call from a reader. Someone whose sign-in ran out is still a visitor: ask again without the account
 * instead of refusing them (the desk itself says so when it only takes questions from members). */
async function asReader<T>(path: string, body: unknown): Promise<T> {
  try {
    return await http.post<T>(path, body);
  } catch (x) {
    if (!(x instanceof ApiError) || x.status !== 401 || isMock()) throw x;
  }
  let res: Response;
  try {
    res = await fetch(`${config.apiUrl}/v1${path}`, { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Could not reach Agora. Check your connection and try again.");
  }
  const data = (await res.json().catch(() => undefined)) as { detail?: unknown } | undefined;
  if (!res.ok) throw new ApiError(res.status, errorMessage(res.status, data?.detail), data?.detail);
  return data as T;
}

const desk = (id: string) => `/frontdesk/desks/${e(id)}`;
const question = (id: string, qid: string) => `${desk(id)}/questions/${e(qid)}`;

export const frontdesk = {
  // ---- desks and helpers
  mine: () => http.get<Desk[]>("/frontdesk/desks/mine"),
  get: (id: string) => http.get<Desk>(desk(id)),
  create: (identifier: string) => http.post<Desk>("/frontdesk/desks", { identifier }),
  settings: (id: string, s: DeskSettings) => http.patch<Desk>(desk(id), s),
  close: (id: string) => http.del<unknown>(desk(id)),
  invite: (id: string, userId: string) => http.post<Desk>(`${desk(id)}/staff`, { user_id: userId }),
  accept: (id: string) => http.post<Desk>(`${desk(id)}/staff/accept`),
  /** Say no to an invitation, or stop helping. */
  leave: async (id: string) => http.del<unknown>(`${desk(id)}/staff/${e((await account.me()).user_id)}`),
  removeHelper: (id: string, userId: string) => http.del<Desk | { left: true }>(`${desk(id)}/staff/${e(userId)}`),
  stats: (id: string) => http.get<DeskStats>(`${desk(id)}/stats`),
  preview: (id: string, text: string) => http.post<Preview>(`${desk(id)}/preview`, { text }),
  sendDigest: (id: string) => http.post<{ sent: number }>(`${desk(id)}/digest/send`),
  // ---- notes
  notes: (id: string) => http.get<Note[]>(`${desk(id)}/notes`),
  addNote: (id: string, n: NoteInput) => http.post<Note>(`${desk(id)}/notes`, n),
  editNote: (id: string, noteId: string, n: Partial<NoteInput>) => http.patch<Note>(`${desk(id)}/notes/${e(noteId)}`, n),
  deleteNote: (id: string, noteId: string) => http.del<unknown>(`${desk(id)}/notes/${e(noteId)}`),
  // ---- the queue
  questions: (id: string, status?: QuestionStatus, offset = 0, limit = 30) =>
    http.get<DeskQuestion[]>(`${desk(id)}/questions`, { status, limit, offset: offset || undefined }),
  question: (id: string, qid: string) => http.get<DeskQuestion>(question(id, qid)),
  answer: (id: string, qid: string, a: AnswerInput) => http.post<DeskQuestion>(`${question(id, qid)}/answer`, a),
  draft: (id: string, qid: string) => http.post<DeskQuestion>(`${question(id, qid)}/draft`),
  approve: (id: string, qid: string, publish: boolean) => http.post<DeskQuestion>(`${question(id, qid)}/approve`, { publish }),
  publish: (id: string, qid: string, published: boolean) => http.post<DeskQuestion>(`${question(id, qid)}/publish`, { published }),
  saveNote: (id: string, qid: string, quotable: boolean) => request<Note>("POST", `${question(id, qid)}/save-note`, { query: { quotable } }),
  dismiss: (id: string, qid: string) => http.post<DeskQuestion>(`${question(id, qid)}/dismiss`),
  ignoreAsker: (id: string, qid: string, ignore: boolean) => http.post<DeskQuestion>(`${question(id, qid)}/ignore-asker`, { ignore }),
  reportAsker: (id: string, qid: string, reason: ReportReason, details: string) => http.post<unknown>(`${question(id, qid)}/report`, { reason, details }),
  // ---- readers
  asked: (offset = 0) => http.get<{ items: AskedItem[]; more: boolean }>("/frontdesk/asked", { offset: offset || undefined }),
  /** `noAi`: the page said that no AI answers here, so none may see the question even if the desk has changed since. */
  ask: (slug: string, text: string, noAi = false) => asReader<AskResult>(`${publicDeskPath(slug)}/ask`, { text, no_ai: noAi }),
  /** A visitor without an account proves it asked the question with the token the ask returned (in the body: CORS). */
  poll: (slug: string, questionId: string, askerToken?: string) =>
    asReader<AskResult>(`${publicDeskPath(slug)}/questions/${e(questionId)}/check`, { asker_token: askerToken ?? "" }),
  withdraw: (slug: string, questionId: string, askerToken?: string) =>
    asReader<unknown>(`${publicDeskPath(slug)}/questions/${e(questionId)}/withdraw`, { asker_token: askerToken ?? "" }),
  reportPublic: (slug: string, reason: ReportReason, details: string, questionId?: string) =>
    http.post<unknown>(`${publicDeskPath(slug)}/report`, { reason, details, question_id: questionId }),
};
