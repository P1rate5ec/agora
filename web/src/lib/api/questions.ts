// Matches services/agora/modules/questions/router.py (README.md there has every shape). Questions: Agora's
// Reddit-style open-questions forum. Post bodies are plain text: render them as text, never as HTML.
import { http } from "./http";

export type QuestionSort = "hot" | "new" | "top" | "controversial" | "active" | "unanswered";
export type QuestionScope = "all" | "home" | "following" | "saved" | "mine" | "group";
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
  { id: "saved", label: "Saved" }, { id: "mine", label: "Mine" },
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
  /** Rank flair from Radiants (reputation). Never on anonymous posts. */
  flair?: { label?: string; tier?: string } | null;
}
/** The viewer is already unnamed on a thread: they asked it anonymously, or posted in it that way. */
export type AnonStanding = "asker" | "replied" | null | undefined;
export interface Community { slug: string; name: string }
export interface QuestionBrief {
  id: string; title: string; excerpt: string; fields: string[];
  /** The community it was posted in (a/<slug>); `communities` is the same as a list, for older screens. */
  community?: Community | null; communities: Community[]; tags: string[];
  audience: Audience; group: { id: string; name: string } | null; anonymous: boolean; author: Author | null;
  status: "open" | "closed" | "removed" | "deleted"; answer_count: number; score: number; answered: boolean;
  created_at: string; last_activity_at: string; edited_at: string | null; my_vote: Vote; following: boolean;
  /** Saved for later: private to the viewer (no count anywhere, never shown to the author). Older servers omit it. */
  saved?: boolean;
  mine: boolean; removed_reason: string | null;
}
export interface Post {
  id: string; kind: "answer" | "reply"; parent_id: string | null; depth: number; body: string;
  status: "visible" | "removed" | "deleted"; author: Author | null; score: number; my_vote: Vote; accepted: boolean;
  created_at: string; edited_at: string | null; mine: boolean; removed_reason: string | null;
  can: { reply: boolean; edit: boolean; delete: boolean; vote: boolean; accept: boolean; moderate?: boolean };
  replies: Post[];
}
export interface QuestionFull extends QuestionBrief {
  /** How a new post by the viewer goes out unless they change it. Older servers omit it. */
  reply_anonymous?: AnonStanding;
  body: string; accepted_post_id: string | null; comment_sort: CommentSort; answers: Post[]; replies: Post[];
  can: { answer: boolean; reply: boolean; edit: boolean; close: boolean; delete: boolean; vote: boolean; accept: boolean; follow: boolean; save?: boolean; moderate?: boolean };
  /** Set by POST /{id}/posts: the new post's id (to scroll to it). */
  post_id?: string;
}
export interface QuestionPage { items: QuestionBrief[]; next_cursor: number | null; needs_fields?: boolean }
export type CommunityStatus = "pending" | "approved" | "rejected" | "suspended";
export interface CommunityCard {
  slug: string; name: string; description?: string; fields?: string[]; status?: CommunityStatus; members?: number;
  questions: number; joined: boolean; role?: "owner" | "admin" | null; from_profile: boolean; review_note?: string;
}
/** An approved community's change of name, description or rules that waits for Agora staff (audit P2-8): the live
 * text stays until they accept it. Only the community's admins (and staff) see it. */
export interface PendingCommunityEdit { name?: string; description?: string; rules?: string; at?: string; by?: string }
export interface CommunityFull extends CommunityCard {
  id: string;
  rules: string; created_at: string | null; banned: boolean;
  /** Admins only: text changes waiting for staff review. */
  pending_edit?: PendingCommunityEdit | null;
  /** Only for the community's admins. */
  admins?: { user_id: string; role: "owner" | "admin"; display_name: string }[];
}
export interface Communities {
  home: CommunityCard[]; popular: CommunityCard[]; tags: string[];
  /** The member's profile fields: questions tagged with them also fill Home. */
  fields?: { slug: string; name: string; from_profile: true }[];
}
export interface CommunityRequest { slug: string; name: string; description: string; rules: string; fields: string[] }
/** `ban_id` is a fresh handle per ban request (audit P2-3): never cache, compare or derive anything from it across
 * requests; only pass it back to lift that one ban. */
export interface CommunityBan { ban_id: string; display_name: string; reason: string; created_at: string }
export interface StaffCommunity {
  slug: string; name: string; description: string; rules: string; fields: string[]; status: CommunityStatus;
  created_by: string | null; requester_name: string; created_at: string | null; review_note: string;
  pending_edit?: PendingCommunityEdit | null;
}
/** The staff queue filters: the four statuses plus "edits" (approved communities with a text change waiting). */
export type StaffQueue = CommunityStatus | "edits";
/** Like the server: 3 to 40 letters or digits of any alphabet with single hyphens between them (2 are enough in
 * Chinese, Japanese and Korean). The server has the last word (one alphabet per word, no look-alikes). */
export const COMMUNITY_SLUG =
  /^(?:(?=.{3,40}$)[\p{L}\p{Nd}][\p{L}\p{M}\p{Nd}-]*[\p{L}\p{M}\p{Nd}]|[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}\p{sc=Hangul}]{2})$/u;
/** Lower case, accents off Latin and Greek letters, other alphabets kept, everything else a hyphen. */
export const fieldSlug = (v: string) => v.normalize("NFKC").toLowerCase().normalize("NFD")
  .replace(/([\p{sc=Latin}\p{sc=Greek}])\p{M}+/gu, "$1").normalize("NFC").replace(/ß/g, "ss")
  .replace(/[^\p{L}\p{M}\p{Nd}]+/gu, "-").replace(/^-+|-+$/g, "");
export const slugify = (v: string) => fieldSlug(v).slice(0, 40).replace(/-+$/, "");
export interface Similar { id: string; title: string; answer_count: number; answered: boolean }
export interface AskBody {
  title: string; body: string; fields: string[]; tags: string[]; audience: Audience; group_id?: string | null;
  anonymous: boolean; community?: string | null;
}
export interface ListQuery {
  scope?: QuestionScope; sort?: QuestionSort; t?: TopWindow; c?: string; field?: string; tag?: string; q?: string;
  group_id?: string; cursor?: number; limit?: number;
}

const enc = encodeURIComponent;
const clean = (q: ListQuery) =>
  Object.fromEntries(Object.entries(q).filter(([, v]) => v !== undefined && v !== "")) as Record<string, string | number>;

export const questions = {
  list: (q: ListQuery = {}) => http.get<QuestionPage>("/questions", clean(q)),
  communities: () => http.get<Communities>("/questions/communities"),
  join: (slug: string, on: boolean) =>
    http.put<{ slug: string; joined: boolean; members: number }>(`/questions/communities/${enc(slug)}/join`, { on }),
  community: (slug: string) => http.get<CommunityFull>(`/questions/communities/${enc(slug)}`),
  requestCommunity: (b: CommunityRequest) => http.post<CommunityFull>("/questions/communities", b),
  editCommunity: (slug: string, b: Partial<Omit<CommunityRequest, "slug">>) =>
    http.patch<CommunityFull>(`/questions/communities/${enc(slug)}`, b),
  addAdmin: (slug: string, userId: string) => http.post<CommunityFull>(`/questions/communities/${enc(slug)}/admins`, { user_id: userId }),
  removeAdmin: (slug: string, userId: string) => http.del<CommunityFull>(`/questions/communities/${enc(slug)}/admins/${enc(userId)}`),
  moderate: (slug: string, kind: "question" | "post", targetId: string, removed: boolean, reason: string) =>
    http.post<{ id: string; status: string }>(`/questions/communities/${enc(slug)}/moderate`, { kind, target_id: targetId, removed, reason }),
  ban: (slug: string, kind: "question" | "post", targetId: string, reason: string) =>
    http.post<{ ban_id: string; slug: string }>(`/questions/communities/${enc(slug)}/bans`, { kind, target_id: targetId, reason }),
  bans: (slug: string) => http.get<{ items: CommunityBan[] }>(`/questions/communities/${enc(slug)}/bans`),
  unban: (slug: string, banId: string) => http.del<void>(`/questions/communities/${enc(slug)}/bans/${enc(banId)}`),
  staffCommunities: (status: StaffQueue = "pending") =>
    http.get<{ items: StaffCommunity[] }>("/questions/staff/communities", { status }),
  reviewCommunity: (slug: string, approve: boolean, note: string) =>
    http.post<StaffCommunity>(`/questions/staff/communities/${enc(slug)}/review`, { approve, note }),
  reviewCommunityEdit: (slug: string, approve: boolean, note: string) =>
    http.post<StaffCommunity>(`/questions/staff/communities/${enc(slug)}/review-edit`, { approve, note }),
  suspendCommunity: (slug: string, on: boolean, note: string) =>
    http.post<StaffCommunity>(`/questions/staff/communities/${enc(slug)}/suspend`, { on, note }),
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
  /** Save for later (or unsave). Private: no event, no notification, no count. */
  save: (id: string, on: boolean) => http.put<{ question_id: string; saved: boolean }>(`/questions/${enc(id)}/save`, { on }),
  report: (id: string, reason: string, details = "") => http.post<{ report_id: string }>(`/questions/${enc(id)}/report`, { reason, details }),
  reportPost: (postId: string, reason: string, details = "") =>
    http.post<{ report_id: string }>(`/questions/posts/${enc(postId)}/report`, { reason, details }),
};

/** "a/marine-biology": how a community is written everywhere (Agora's r/). */
export const communityLabel = (slug: string) => `a/${slug}`;
