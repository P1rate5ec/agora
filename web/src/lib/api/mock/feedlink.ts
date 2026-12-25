/** Mock of the feed-link routes (services/agora/modules/account/feedlink.py). */
import { firstDayScenario } from "./onboarding";

type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });

interface MockState { feedLinked: boolean; reconnect: boolean }
const fresh = (): MockState => ({
  feedLinked: false,
  reconnect: false,
});
let st = fresh();
export function resetFeedlink(): void {
  st = fresh();
}

export const FEED_RECONNECT_DETAIL = "Your feed connection expired or was revoked. Connect your feed again (Settings > Connect your feed).";
/** Tests and the dev server (?mockFeedReconnect): the feed engine refused the member's token (feed/reconnect.py). */
export function setMockFeedReconnect(on: boolean): void { st.reconnect = on; if (on) st.feedLinked = true; }
const GUARDED_READS = /^\/feed\/(home|bookmarks|for-you)$/;
const GUARDED = /^\/feed\/(follow\/|posts|media|groups\/[^/]+\/share-summary)/;
/** The safety actions' 409 (services feed/reconnect.py SAFETY_DETAIL): it names reporting as the way to a takedown. */
export const FEED_RECONNECT_SAFETY_DETAIL = "Your feed connection expired or was revoked, so Agora cannot act on the feed for you right now. "
  + "Connect your feed again (Settings > Connect your feed) and try again. To have a post taken down at once, report it: "
  + "staff can remove it without your feed connection.";
/** Delete your post, unfollow, unlike, unrepost, unbookmark. */
const SAFETY = /^\/feed\/(posts\/[^/]+(\/(like|repost|bookmark))?|follow\/[^/]+)$/;
/** While the mark is set, guarded feed reads answer an empty list with feed_linked false and writes a 409. */
export function feedReconnectGate(method: string, path: string): { read: Obj | null; detail?: string } | null {
  // The first-day member has not connected a feed yet: the reads say so (writes go on to the normal mock).
  if (!st.feedLinked && method === "GET" && GUARDED_READS.test(path) && firstDayScenario()) return { read: { items: [], feed_linked: false } };
  if (!st.reconnect) return null;
  if (method === "GET" && GUARDED_READS.test(path)) return { read: { items: [], feed_linked: false } };
  if (GUARDED.test(path)) return { read: null, ...(method === "DELETE" && SAFETY.test(path) ? { detail: FEED_RECONNECT_SAFETY_DETAIL } : {}) };
  return null;
}

export function feedlinkMock(method: string, path: string, _body: unknown, _me: string): Res {
  void _me;
  void _body;
  if (path === "/account/feed/link") {
    if (method === "GET") return ok({ linked: st.feedLinked, account_id: st.feedLinked ? "m_u_ada" : null, status: st.feedLinked ? "ok" : "not_linked" });
    if (method === "POST") {
      st.feedLinked = true; // the mock "authorize" step approves immediately
      st.reconnect = false;
      return ok({ authorize_url: "/?feed=linked", expires_in: 600 });
    }
  }
  return { hit: false };
}
