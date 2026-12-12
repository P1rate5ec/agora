// Review C2: the mock Saved list pages with `max_id` like the API, so mock mode shows the paging too.
import { feedSocialMock, resetFeedSocial } from "@/lib/api/mock/feedsocial";
import type { FeedStatus } from "@/lib/api/feed";

const post = (i: number): FeedStatus => ({ id: `p${i}`, created_at: "2026-01-01T00:00:00Z" } as FeedStatus);
const lists = { timeline: Array.from({ length: 10 }, (_, i) => post(i)), forYou: [] };
const author = { user_id: "u_me", display_name: "Me" };
const call = (method: string, path: string, query: Record<string, unknown> = {}) =>
  feedSocialMock(lists, method, path, undefined, "u_me", author, query) as { hit: true; out: { items: FeedStatus[]; next_max_id: string | null } };

it("pages saved posts with next_max_id and ends with null", () => {
  resetFeedSocial();
  for (let i = 0; i < 10; i++) call("POST", `/feed/posts/p${i}/bookmark`);
  const seen: string[] = [];
  let cursor: string | null = null;
  for (let n = 0; n < 5; n++) {
    const r: { items: FeedStatus[]; next_max_id: string | null } = call("GET", "/feed/bookmarks", { limit: 20, max_id: cursor ?? undefined }).out;
    seen.push(...r.items.map((s) => s.id));
    cursor = r.next_max_id;
    if (!cursor) break;
  }
  expect(cursor).toBeNull();
  expect(seen).toEqual(Array.from({ length: 10 }, (_, i) => `p${9 - i}`));
});
