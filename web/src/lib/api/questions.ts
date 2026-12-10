// Matches services/agora/modules/questions/router.py (README.md there has every shape). Questions: Agora's
// Reddit-style open-questions forum. Post bodies are plain text: render them as text, never as HTML.
import { http } from "./http";

export type QuestionSort = "hot" | "new" | "top" | "controversial" | "active" | "unanswered";
export type QuestionScope = "all" | "home" | "following" | "mine" | "group";
export type TopWindow = "day" | "week" | "month" | "year" | "all";
export type CommentSort = "best" | "top" | "new" | "old" | "controversial";
export type Audience = "members" | "connections" | "group";
export type Vote = -1 | 0 | 1;

export const QUESTION_SORTS: { id: QuestionSort; label: string }[] = [
  { id: "hot", label: "Hot" }, { id: "new", label: "New" }, { id: "top", label: "Top" },
  { id: "controversial", label: "Controversial" }, { id: "unanswered", label: "Unanswered" },
];
export const QUESTION_SCOPES: { id: Exclude<QuestionScope, "group">; label: string }[] = [
  { id: "all", label: "All" }, { id: "home", label: "My communities" }, { id: "following", label: "Following" },
  { id: "mine", label: "Mine" },
];
export const TOP_WINDOWS: { id: TopWindow; label: string }[] = [
  { id: "day", label: "Today" }, { id: "week", label: "This week" }, { id: "month", label: "This month" },
  { id: "year", label: "This year" }, { id: "all", label: "All time" },
];
export const COMMENT_SORTS: { id: CommentSort; label: string }[] = [
  { id: "best", label: "Best" }, { id: "top", label: "Top" }, { id: "new", label: "New" }, { id: "old", label: "Old" },
  { id: "controversial", label: "Controversial" },
];
export const REPORT_REASONS = [
  { id: "spam", label: "Spam" }, { id: "harassment", label: "Harassment" },
  { id: "violence", label: "Incitement to violence" }, { id: "illegal", label: "Illegal content" },
  { id: "other", label: "Something else" },
] as const;

export interface Author {
  /** null when the post is anonymous (to everyone but its author) or the account was erased. */
  user_id: string | null;
  display_name: string;
  anonymous: boolean;
  mine: boolean;
  career_stage?: string;
  fields?: string[];
}
export interface Community { slug: string; name: string }
export interface QuestionBrief {
  id: string; title: string; excerpt: string; fields: string[]; communities: Community[]; tags: string[];
  audience: Audience; group: { id: string; name: string } | null; anonymous: boolean; author: Author | null;
  status: "open" | "closed" | "removed" | "deleted"; answer_count: number; score: number; answered: boolean;
  created_at: string; last_activity_at: string; edited_at: string | null; my_vote: Vote; following: boolean;
  mine: boolean; removed_reason: string | null;
}
export interface Post {
  id: string; kind: "answer" | "reply"; parent_id: string | null; depth: number; body: string;
  status: "visible" | "removed" | "deleted"; author: Author | null; score: number; my_vote: Vote; accepted: boolean;
  created_at: string; edited_at: string | null; mine: boolean; removed_reason: string | null;
  can: { reply: boolean; edit: boolean; delete: boolean; vote: boolean; accept: boolean };
  replies: Post[];
}
export interface QuestionFull extends QuestionBrief {
  body: string; accepted_post_id: string | null; comment_sort: CommentSort; answers: Post[]; replies: Post[];
  can: { answer: boolean; reply: boolean; edit: boolean; close: boolean; delete: boolean; vote: boolean; accept: boolean; follow: boolean };
  /** Set by POST /{id}/posts: the new post's id (to scroll to it). */
  post_id?: string;
}
export interface QuestionPage { items: QuestionBrief[]; next_cursor: number | null; needs_fields?: boolean }
export interface CommunityCard { slug: string; name: string; questions: number; joined: boolean; from_profile: boolean }
export interface Communities { home: CommunityCard[]; popular: CommunityCard[]; tags: string[] }
export interface Similar { id: string; title: string; answer_count: number; answered: boolean }
export interface AskBody {
  title: string; body: string; fields: string[]; tags: string[]; audience: Audience; group_id?: string | null;
  anonymous: boolean;
}
export interface ListQuery {
  scope?: QuestionScope; sort?: QuestionSort; t?: TopWindow; field?: string; tag?: string; q?: string;
  group_id?: string; cursor?: number; limit?: number;
}

const enc = encodeURIComponent;
const clean = (q: ListQuery) =>
  Object.fromEntries(Object.entries(q).filter(([, v]) => v !== undefined && v !== "")) as Record<string, string | number>;

export const questions = {
  list: (q: ListQuery = {}) => http.get<QuestionPage>("/questions", clean(q)),
  communities: () => http.get<Communities>("/questions/communities"),
  join: (slug: string, on: boolean) => http.put<{ slug: string; joined: boolean }>(`/questions/communities/${enc(slug)}/join`, { on }),
  similar: (title: string) => http.get<{ items: Similar[] }>("/questions/similar", { title }),
  get: (id: string, sort: CommentSort = "best") => http.get<QuestionFull>(`/questions/${enc(id)}`, { sort }),
  ask: (b: AskBody) => http.post<QuestionFull>("/questions", b),
  edit: (id: string, b: Partial<Pick<AskBody, "title" | "body" | "fields" | "tags">>) => http.patch<QuestionFull>(`/questions/${enc(id)}`, b),
  remove: (id: string) => http.del<void>(`/questions/${enc(id)}`),
  close: (id: string, on: boolean) => http.post<QuestionFull>(`/questions/${enc(id)}/close`, { on }),
  post: (id: string, b: { body: string; parent_id?: string | null; kind?: "answer" | "reply"; anonymous?: boolean }) =>
    http.post<QuestionFull>(`/questions/${enc(id)}/posts`, b),
  editPost: (postId: string, body: string) => http.patch<QuestionFull>(`/questions/posts/${enc(postId)}`, { body }),
  removePost: (postId: string) => http.del<void>(`/questions/posts/${enc(postId)}`),
  vote: (id: string, value: Vote) => http.put<{ target_id: string; score: number; my_vote: Vote }>(`/questions/${enc(id)}/vote`, { value }),
  votePost: (postId: string, value: Vote) => http.put<{ target_id: string; score: number; my_vote: Vote }>(`/questions/posts/${enc(postId)}/vote`, { value }),
  accept: (id: string, postId: string | null) => http.put<QuestionFull>(`/questions/${enc(id)}/accept`, { post_id: postId }),
  follow: (id: string, on: boolean) => http.put<{ question_id: string; following: boolean }>(`/questions/${enc(id)}/follow`, { on }),
  report: (id: string, reason: string, details = "") => http.post<{ report_id: string }>(`/questions/${enc(id)}/report`, { reason, details }),
  reportPost: (postId: string, reason: string, details = "") =>
    http.post<{ report_id: string }>(`/questions/posts/${enc(postId)}/report`, { reason, details }),
};

/** "a/marine-biology": how a community is written everywhere (Agora's r/). */
export const communityLabel = (slug: string) => `a/${slug}`;
