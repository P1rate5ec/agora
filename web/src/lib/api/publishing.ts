// Matches services/agora/modules/publishing (README.md there has the flow and every route): manuscripts, preprints,
// open peer review and overlay journals. Texts are written by other people: render them as text, never as HTML.
import { authedFetch, errorMessage, ApiError, http, isMock, upload } from "./http";

export type ManuscriptStatus = "draft" | "ready" | "preprint_posted" | "under_review" | "reviewed" | "accepted" | "published" | "withdrawn";
export type Can = "edit" | "set_authors" | "reopen" | "mark_ready" | "step_down" | "delete" | "add_version" | "confirm" | "post"
  | "invite" | "close_round" | "revise" | "submit_journal" | "withdraw" | "claim_badge" | "figures";
export type Recommendation = "accept" | "minor" | "major" | "reject";
export type DoiStatus = "none" | "test" | "pending" | "submitted" | "failed";

export interface ManuscriptRow {
  id: string; title: string; status: ManuscriptStatus; license: string; format: string; round: number; group_id: string;
  group_name: string; doi: string | null; is_test: boolean; updated_at: string; version: number; authors: string[];
  confirmed: number; i_am_author: boolean; needs_my_confirmation: boolean;
}
export interface Version {
  id: string; number: number; sha256: string; seal_id: string | null; doi: string | null; is_test: boolean; note: string;
  created_at: string; created_by_name: string; words: number; content?: string; format?: string;
}
/** `gone`: the account was deleted; the name stays on the versions this person approved. */
export interface AuthorRow { user_id: string; name: string; roles: string[]; source: string; confirmed: boolean; gone?: boolean }
export interface Package {
  target: string; files: Record<string, string>; metadata: Record<string, unknown>; checklist: string[]; statement: string;
}
export interface Deposit {
  id: string; manuscript_id: string; version_id: string; target: Target; target_name: string;
  status: "sending" | "published" | "failed" | "package_prepared" | "cancelled";
  doi: string | null; is_test: boolean; error: string; package: Package | null; created_at: string | null; statement: string;
}
export interface Manuscript {
  id: string; group_id: string; group_name: string; title: string; abstract: string; format: "markdown" | "latex"; keywords: string[];
  license: string; funding: string[]; references: string[]; status: ManuscriptStatus; doi: string | null; is_test: boolean;
  round: number; withdrawn_reason: string; authors: AuthorRow[]; versions: Version[]; statement: string;
  /** Stands for the text, details and author list on this page; sent back when an author agrees. */
  approval: string;
  waiting_for: string[]; missing: ("text" | "abstract" | "authors")[]; me: { member: boolean; author: boolean; orcid_consent: boolean };
  can: Can[]; deposits: Deposit[]; zenodo_ready: boolean; doi_ready: boolean; orcid_ready: boolean; journals_enabled: boolean;
}
export type Target = "zenodo" | "arxiv" | "biorxiv" | "medrxiv";
export interface DiffLine { op: "same" | "add" | "del" | "skip"; text: string }
export interface Diff { old: number; new: number; too_long: boolean; lines: DiffLine[]; added: number; removed: number }

export interface Suggestion { user_id: string; display_name: string; score: number | null; why: string | null; other_field: boolean }
export interface RoundState {
  round: number; invited: number; reviews_in: number; waiting: boolean;
  invited_by_me: { user_id: string; display_name: string; withdrawn: boolean }[];
}
export interface ReviewParts { summary: string; strengths: string; weaknesses: string; comments: string }
export interface Review extends ReviewParts {
  id: string; manuscript_id: string; round: number; recommendation: Recommendation; signed: boolean; doi: string | null;
  doi_status: DoiStatus; seal_id: string | null; mine: boolean; date: string; orcid_credit: boolean | null;
  reviewer_id?: string | null; reviewer_name?: string; reviewer_alias?: string;
  responses: { id: string; author_id: string; author_name: string; text: string; date: string }[];
}
export type InvitationStatus = "invited" | "accepted" | "declined" | "submitted" | "withdrawn" | "expired";
export interface InvitationRow {
  id: string; manuscript_id: string; round: number; status: InvitationStatus; anonymous: boolean; due_at: string | null;
  manuscript_title: string; has_draft: boolean; created_at: string;
}
export interface ReviewDraft extends ReviewParts { recommendation: Recommendation | "" }
export interface Invitation extends InvitationRow {
  why: string; abstract: string; keywords: string[]; doi: string | null; authors: string[]; draft: ReviewDraft | null;
  round_open: boolean; doi_ready: boolean; orcid_ready: boolean; reviews: Review[];
}
export interface ReviewCopy {
  title: string; abstract: string; format: string; doi: string | null; round: number; version: number | null; content: string;
  references: string[]; keywords: string[];
}

export interface Integrity {
  similarity: { status: string; compared_with: number; max_overlap: number; matches: { manuscript_id: string; same_group: boolean; title: string; contained: number }[] };
  figures: { status: string; count: number; duplicates: { figure: string; matches: string; distance: number; scope: "same_manuscript" | "other_manuscript" }[] };
  references: { status: string; flags: string[]; count: number; with_doi: number; invalid_dois: { index: number; doi: string }[];
    duplicates: { index: number; same_as: number }[]; self_citations: number; self_citation_ratio: number };
  flags: string[];
  /** Only in the editor's report: what outside services said, or that none is connected. */
  external?: { similarity?: { status?: string }; paper_mill?: { status?: string } };
}
export interface Figure { id: string; filename: string; width: number; height: number }
export type BadgeKind = "peer_reviewed" | "replicated" | "open_data" | "open_code";
export interface Badge { kind: BadgeKind; evidence: Record<string, unknown>; evidence_sha256: string; seal_id: string | null; at: string }
export interface RegistryRecord { id: string; kind: string; title: string; license: string; license_name?: string; visibility: string }

export type BoardRole = "editor_in_chief" | "handling_editor" | "board_member";
export type PolicyKey = "peer_review" | "ai_use" | "conflict_of_interest" | "corrections" | "ethics";
export interface JournalRow {
  id: string; name: string; field: string; description: string; status: "setup" | "active" | "paused"; issn: string | null;
  articles: number; my_role: BoardRole | null; my_invitation_open: boolean;
}
export interface BoardPerson { user_id: string; display_name: string; role: BoardRole; accepted: boolean }
export type SubmissionStatus = "selected" | "revise" | "accepted" | "rejected" | "published" | "withdrawn";
export interface SubmissionRow {
  id: string; journal_id: string; journal_name: string; manuscript_id: string; manuscript_title: string; status: SubmissionStatus;
  origin: "author" | "editor"; doi: string | null; doi_status: DoiStatus; is_test: boolean; created_at: string; published_at: string | null;
}
export interface Article extends SubmissionRow { abstract: string; authors: string[] }
export interface Journal {
  id: string; name: string; field: string; description: string; issn: string; issn_is_placeholder: boolean;
  policies: Record<PolicyKey, string>; status: "setup" | "active" | "paused"; activation_problems: string[]; board: BoardPerson[];
  invited: BoardPerson[]; my_role: BoardRole | null; my_invitation: BoardRole | null; statement: string;
  articles: Article[]; can_edit: boolean; is_admin: boolean;
}
export interface Candidate { id: string; title: string; abstract: string; doi: string; is_test: boolean; keywords: string[]; authors: string[] }
export interface Submission extends SubmissionRow {
  decisions: { editor_id: string; editor_name: string; decision: "accept" | "reject" | "revise"; reasoning: string; date: string }[];
  consents: { name: string; agreed: boolean }[];
  /** The viewer is an author and already agreed to this publication. */
  i_agreed?: boolean;
}
export interface Desk extends Submission {
  can: ("decide" | "publish")[]; integrity: Integrity; reviews: Review[];
  paper: { manuscript_id: string; title: string; abstract: string; format: string; doi: string | null; license: string; authors: string[]; version: number | null; content: string; references: string[] };
}
export interface PublicPaper {
  id: string; title: string; abstract: string; keywords: string[]; license: string; format: string; doi: string; is_test: boolean;
  withdrawn: boolean; withdrawn_reason: string; authors: { name: string; roles: string[]; earlier_only?: boolean }[]; references: string[]; funding: string[];
  content: string | null; versions: { number: number; doi: string; is_test: boolean; date: string }[];
  reviews: (ReviewParts & { id: string; round: number; recommendation: Recommendation; signed: boolean; reviewer: string; date: string;
    doi: string | null; doi_status: DoiStatus; is_test: boolean; responses: { author_name: string; text: string; date: string }[] })[];
  articles: { id: string; journal: string; issn: string | null; doi: string | null; doi_status: DoiStatus; is_test: boolean; date: string | null }[];
  statement: string;
}

const e = encodeURIComponent;
const M = (id: string) => `/publishing/manuscripts/${e(id)}`;
const J = (id: string) => `/publishing/journals/${e(id)}`;
const S = (jid: string, sid: string) => `${J(jid)}/submissions/${e(sid)}`;
const I = (id: string) => `/publishing/invitations/${e(id)}`;

export interface NewManuscript { group_id: string; title: string; format: string; license: string }
export interface Meta { title?: string; abstract?: string; format?: string; keywords?: string[]; license?: string; funding?: string[]; references?: string[] }

export const publishing = {
  // manuscripts
  list: () => http.get<ManuscriptRow[]>("/publishing/manuscripts"),
  create: (m: NewManuscript) => http.post<Manuscript>("/publishing/manuscripts", m),
  get: (id: string) => http.get<Manuscript>(M(id)),
  update: (id: string, m: Meta) => http.patch<Manuscript>(M(id), m),
  remove: (id: string) => http.del<void>(M(id)),
  withdraw: (id: string, reason: string) => http.post<Manuscript>(`${M(id)}/withdraw`, { reason }),
  addVersion: (id: string, content: string, note: string) => http.post<{ id: string; number: number }>(`${M(id)}/versions`, { content, note }),
  version: (id: string, n: number) => http.get<Version & { content: string }>(`${M(id)}/versions/${n}`),
  diff: (id: string, from: number, to: number) => http.get<Diff>(`${M(id)}/diff`, { old: from, new: to }),
  /** The source text as a file. Browsers only show us the server's file name on the same address, so `format` names it otherwise. */
  download: async (id: string, n: number, format: string): Promise<{ blob: Blob; name: string }> => {
    const plain = `manuscript-v${n}.${format === "latex" ? "tex" : "md"}`;
    if (isMock()) {
      const v = await publishing.version(id, n);
      return { blob: new Blob([v.content], { type: "text/plain" }), name: plain };
    }
    const res = await authedFetch("GET", `${M(id)}/versions/${n}/download`);
    if (!res.ok) throw new ApiError(res.status, errorMessage(res.status, ((await res.json().catch(() => ({}))) as { detail?: unknown }).detail));
    const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? plain;
    return { blob: await res.blob(), name };
  },
  setAuthors: (id: string, manual: { user_id: string; roles: string[] }[]) => http.post<AuthorRow[]>(`${M(id)}/authors/sync`, { manual }),
  authorsFromLedger: (id: string, ledger_subject_id: string) => http.post<AuthorRow[]>(`${M(id)}/authors/sync`, { ledger_subject_id }),
  confirm: (id: string, version_id: string, approval: string, orcid_consent: boolean) => http.post<unknown>(`${M(id)}/authors/confirm`, { version_id, approval, orcid_consent }),
  stepDown: (id: string) => http.post<void>(`${M(id)}/authors/step-down`),
  ready: (id: string) => http.post<Manuscript>(`${M(id)}/ready`),
  reopen: (id: string) => http.post<Manuscript>(`${M(id)}/reopen`),
  post: (id: string, target: Target, version_id: string, post_to_feed: boolean) => http.post<Deposit>(`${M(id)}/preprint`, { target, version_id, post_to_feed }),
  reportPosted: (id: string, depositId: string, identifier: string, post_to_feed: boolean) =>
    http.post<Deposit>(`${M(id)}/deposits/${e(depositId)}/confirm`, { identifier, post_to_feed }),
  cancelDeposit: (id: string, depositId: string) => http.del<void>(`${M(id)}/deposits/${e(depositId)}`),
  badges: (id: string) => http.get<Badge[]>(`${M(id)}/badges`),
  claimBadge: (id: string, b: { kind: "open_data" | "open_code"; url: string; sha256?: string; ip_record_id?: string }) => http.post<unknown>(`${M(id)}/badges/open`, b),
  figures: (id: string) => http.get<Figure[]>(`${M(id)}/figures`),
  addFigure: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return upload<Figure>(`${M(id)}/figures`, form);
  },
  removeFigure: (id: string, figureId: string) => http.del<void>(`${M(id)}/figures/${e(figureId)}`),
  integrity: (id: string) => http.get<Integrity>(`${M(id)}/integrity`),
  // review, the authors' side
  suggest: (id: string) => http.get<{ candidates: Suggestion[]; excluded_count: number }>(`${M(id)}/reviewers/suggest`),
  round: (id: string) => http.get<RoundState>(`${M(id)}/invitations`),
  invite: (id: string, reviewer_id: string, due_days: number, why: string) => http.post<unknown>(`${M(id)}/invitations`, { reviewer_id, due_days, why }),
  uninvite: (id: string, reviewerId: string) => http.del<void>(`${M(id)}/invitations/${e(reviewerId)}`),
  reviews: (id: string) => http.get<Review[]>(`${M(id)}/reviews`),
  reply: (reviewId: string, text: string) => http.post<unknown>(`/publishing/reviews/${e(reviewId)}/responses`, { text }),
  closeRound: (id: string) => http.post<Manuscript>(`${M(id)}/close-round`),
  revise: (id: string, content: string, note: string) => http.post<Manuscript>(`${M(id)}/revision`, { content, note }),
  // review, the reviewer's side
  invitations: () => http.get<InvitationRow[]>("/publishing/invitations/mine"),
  invitation: (id: string) => http.get<Invitation>(I(id)),
  respond: (id: string, accept: boolean, anonymous: boolean) => http.post<InvitationRow>(`${I(id)}/respond`, { accept, anonymous }),
  reviewCopy: (id: string) => http.get<ReviewCopy>(`${I(id)}/manuscript`),
  saveDraft: (id: string, d: ReviewDraft) => http.put<void>(`${I(id)}/draft`, d),
  submitReview: (id: string, d: ReviewDraft, signed: boolean, orcid_credit: boolean) => http.post<Review>(`${I(id)}/review`, { ...d, signed, orcid_credit }),
  // journals
  journals: () => http.get<JournalRow[]>("/publishing/journals"),
  journal: (id: string) => http.get<Journal>(J(id)),
  createJournal: (j: { name: string; field: string; description: string }) => http.post<Journal>("/publishing/journals", j),
  updateJournal: (id: string, j: { name?: string; field?: string; description?: string; policies?: Partial<Record<PolicyKey, string>> }) => http.patch<Journal>(J(id), j),
  addBoard: (id: string, user_id: string, role: BoardRole) => http.post<Journal>(`${J(id)}/board`, { user_id, role }),
  removeBoard: (id: string, userId: string) => http.del<void>(`${J(id)}/board/${e(userId)}`),
  answerBoard: (id: string, accept: boolean) => http.post<void>(`${J(id)}/board/answer`, { accept }),
  activate: (id: string, issn: string) => http.post<Journal>(`${J(id)}/activate`, issn ? { issn } : {}),
  candidates: (id: string) => http.get<Candidate[]>(`${J(id)}/candidates`),
  papers: (id: string) => http.get<SubmissionRow[]>(`${J(id)}/submissions`),
  pick: (id: string, manuscript_id: string) => http.post<Submission>(`${J(id)}/submissions`, { manuscript_id }),
  submit: (journalId: string, manuscript_id: string) => http.post<Submission>(`${J(journalId)}/submit`, { manuscript_id }),
  submissions: (id: string) => http.get<Submission[]>(`${M(id)}/submissions`),
  desk: (jid: string, sid: string) => http.get<Desk>(S(jid, sid)),
  decide: (jid: string, sid: string, decision: "accept" | "reject" | "revise", reasoning: string) => http.post<Submission>(`${S(jid, sid)}/decision`, { decision, reasoning }),
  consent: (jid: string, sid: string) => http.post<unknown>(`${S(jid, sid)}/consent`),
  resubmit: (jid: string, sid: string) => http.post<Submission>(`${S(jid, sid)}/resubmit`),
  withdrawFromJournal: (jid: string, sid: string) => http.post<Submission>(`${S(jid, sid)}/withdraw`),
  publish: (jid: string, sid: string) => http.post<Submission>(`${S(jid, sid)}/publish`),
  // other modules, for pickers (nobody types an id)
  ledgerProjects: async (groupId: string): Promise<string[]> => {
    const rows = await http.get<{ subject_id: string }[]>(`/ledger/groups/${e(groupId)}/contributions`);
    return [...new Set(rows.map((r) => r.subject_id))];
  },
  registryRecords: async () => (await http.get<{ records: RegistryRecord[] }>("/ipregistry/records")).records,
};

export const CREDIT_ROLES = ["Conceptualization", "Data curation", "Formal analysis", "Funding acquisition", "Investigation", "Methodology",
  "Project administration", "Resources", "Software", "Supervision", "Validation", "Visualization", "Writing - original draft",
  "Writing - review & editing"] as const;
export const LICENSES = [
  { value: "CC-BY-4.0", label: "CC BY 4.0: anyone may reuse it if they name you" },
  { value: "CC-BY-SA-4.0", label: "CC BY-SA 4.0: reuse with your name, under the same licence" },
  { value: "CC-BY-NC-4.0", label: "CC BY-NC 4.0: reuse with your name, not for commercial use" },
  { value: "CC0-1.0", label: "CC0: no conditions at all" },
];
