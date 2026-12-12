// Optimistic posts: what the member just sent, shown in place (marked "posting…") until the server's thread arrives.
import type { Author, Post, QuestionFull } from "@/lib/api/questions";

export interface Pending { id: string; body: string; anonymous: boolean; parentId: string | null; depth: number }

// The member's own name is not needed: "You" (or "Anonymous") is enough for the second it takes to post, and no id
// is attached, so an anonymous post carries nothing that could identify it even locally.
const me = (anonymous: boolean): Author => ({ user_id: null, display_name: anonymous ? "Anonymous" : "You", anonymous, mine: false });

function toPost(p: Pending): Post {
  return {
    id: p.id, kind: p.parentId ? "reply" : "answer", parent_id: p.parentId, depth: p.depth, body: p.body, status: "visible",
    author: me(p.anonymous), score: 1, my_vote: 0, accepted: false, created_at: new Date().toISOString(), edited_at: null, mine: true,
    removed_reason: null, can: { reply: false, edit: false, delete: false, vote: false, accept: false }, replies: [],
  };
}

function insert(list: Post[], items: Pending[]): Post[] {
  return list.map((p) => {
    const mine = items.filter((x) => x.parentId === p.id).map(toPost);
    return { ...p, replies: [...insert(p.replies, items), ...mine] };
  });
}

/** The question with pending posts put where they will land: new answers after the others, replies under their parent. */
export function withPending(q: QuestionFull, pending: Pending[]): QuestionFull {
  if (!pending.length) return q;
  return { ...q, answers: [...insert(q.answers, pending), ...pending.filter((x) => !x.parentId).map(toPost)], replies: insert(q.replies, pending) };
}
