/** Mock of GET /feed/users/{user_id}/posts (services feed/userposts.py): one member's posts the viewer may see, newest
 * first, `{items, feed_linked, muted, next_max_id}`; `next_max_id` is the last item's id, null at the end. A blocked
 * member answers 404 like a missing one. */
import type { FeedStatus } from "../feed";
import type { UserPosts } from "../profile";

interface Db { timeline: FeedStatus[]; forYou: FeedStatus[]; blocks: string[]; profiles: Record<string, unknown> }

export function userPostsMock(db: Db, userId: string, query: Record<string, unknown>, me: string): UserPosts {
  if (!db.profiles[userId] || db.blocks.includes(userId)) throw Object.assign(new Error("Not found"), { status: 404 });
  const limit = Math.min(Math.max(Number(query.limit ?? 20) || 20, 1), 40);
  const seen = new Set<string>();
  const all = [...db.timeline, ...db.forYou].filter((s) => s.author?.user_id === userId && !seen.has(s.id) && seen.add(s.id))
    .sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  const maxId = query.max_id ? String(query.max_id) : null;
  const start = maxId ? all.findIndex((s) => s.id === maxId) + 1 : 0;
  const page = maxId && start === 0 ? [] : all.slice(start, start + limit);
  const end = start + limit >= all.length;
  return {
    items: page.map((s) => ({ ...s, mine: userId === me })), feed_linked: true, muted: false,
    next_max_id: end || page.length === 0 ? null : page[page.length - 1]!.id,
  };
}
