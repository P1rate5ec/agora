// Matches services/agora/modules/coldread/router.py. Every time (the 60 seconds, the deadline) is the server's.
import { http } from "./http";
import type { ReportReason } from "./moderation";

const e = encodeURIComponent;

export type AnswerKey = "about" | "found" | "matters" | "confused";
export type Answers = Record<AnswerKey, string>;
export interface ReaderStatus {
  volunteer: boolean; reads_given: number; helpful_reads: number; readers_next: number; reads_left_today: number;
  /** An AI model is available on this server / this member allows AI with their own words. */
  ai_ready: boolean; ai_opted_in: boolean;
}
export interface Invitation { assignment_id: string; status: "invited" | "opened"; expires_at?: string; seconds_left?: number; answer_deadline?: string }
/** An opened read: `text` is there only while `seconds_left` is above zero. */
export interface Read {
  assignment_id: string; status: string; title: string; text: string; notice: string;
  window_seconds: number; seconds_left: number; answer_deadline: string; questions: Answers;
}
export type Target = "anyone" | "outside_field" | "field";
export interface SubmissionInput { title: string; abstract: string; target: Target; target_field?: string }
export interface SubmissionRow { id: string; title: string; status: "open" | "closed"; readers_wanted: number; readings: number; created_at: string }
export interface Reading {
  id: string; label: string; ai: boolean; understood: Answers; helpful: boolean | null; can_thank_by_name: boolean;
  terms_used: string[]; terms_missed: string[];
}
export interface Submission {
  id: string; title: string; abstract: string; target: Target; target_field: string | null; status: "open" | "closed";
  seal_id: string | null; readers_wanted: number; pending_readers: number; created_at: string; open_until: string;
  readings: Reading[]; terms_missed_by_all: string[]; comparison: string | null; comparison_by: "llm" | "heuristic" | null;
  invited?: number;
  /** People who saw the text so far, and the most who ever can. */
  opened_by: number; max_opens: number;
}

const sub = (id: string) => `/coldread/submissions/${e(id)}`;
const read = (id: string) => `/coldread/reads/${e(id)}`;
const reading = (id: string) => `/coldread/readings/${e(id)}`;

export const coldread = {
  me: () => http.get<ReaderStatus>("/coldread/me"),
  volunteer: (active: boolean) => http.post<unknown>("/coldread/volunteer", { active }),
  // ---- reading
  invitations: () => http.get<Invitation[]>("/coldread/invitations"),
  open: (id: string) => http.post<Read>(`${read(id)}/open`, { ack_confidentiality: true }),
  current: (id: string) => http.get<Read>(read(id)),
  answer: (id: string, a: Answers, thanksOk: boolean) => http.post<unknown>(`${read(id)}/answer`, { ...a, thanks_ok: thanksOk }),
  decline: (id: string, neverAgain = false) => http.post<unknown>(`${read(id)}/decline`, { never_again: neverAgain }),
  reportAbstract: (id: string, reason: ReportReason, details: string) => http.post<unknown>(`${read(id)}/report`, { reason, details }),
  // ---- my abstracts
  submit: (s: SubmissionInput) => http.post<Submission>("/coldread/submissions", s),
  mine: (offset = 0) => http.get<{ items: SubmissionRow[]; more: boolean }>("/coldread/submissions", { offset: offset || undefined }),
  get: (id: string) => http.get<Submission>(sub(id)),
  close: (id: string) => http.post<Submission>(`${sub(id)}/close`),
  compare: (id: string) => http.post<unknown>(`${sub(id)}/compare`),
  aiReader: (id: string) => http.post<unknown>(`${sub(id)}/ai-reader`),
  remove: (id: string) => http.del<unknown>(sub(id)),
  helpful: (readingId: string, helpful: boolean, note: string) =>
    http.post<{ helpful: boolean; assist_created: boolean }>(`${reading(readingId)}/helpful`, { helpful, note }),
  reportReading: (readingId: string, reason: ReportReason, details: string) => http.post<unknown>(`${reading(readingId)}/report`, { reason, details }),
};
