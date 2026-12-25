/** Mock of the feed-link and anomaly-match routes (services/agora/modules/account/feedlink.py, anomaly/router.py). */
import { firstDayScenario } from "./onboarding";

type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });

interface MockState { feedLinked: boolean; reconnect: boolean; matches: Obj[] }
const fresh = (): MockState => ({
  feedLinked: false,
  reconnect: false,
  matches: [{ match_id: "am_1", my_entry_id: "an_1", my_consent: null, status: "pending", message: "Someone else has logged a similar anomaly.", other_consented: true }],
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
const view = (m: Obj): Obj => {
  const rest = { ...m };
  delete rest.other_consented;
  return m.status === "introduced" ? { ...rest, introduction: { handle: "h_7f3a", persona: "Curious Heron", their_seal: null, note: "Nothing has been sent." } } : rest;
};

export function feedlinkMock(method: string, path: string, _body: unknown, _me: string): Res {
  void _me;
  const b = (_body ?? {}) as Obj;
  if (path === "/account/feed/link") {
    if (method === "GET") return ok({ linked: st.feedLinked, account_id: st.feedLinked ? "m_u_ada" : null, status: st.feedLinked ? "ok" : "not_linked" });
    if (method === "POST") {
      st.feedLinked = true; // the mock "authorize" step approves immediately
      st.reconnect = false;
      return ok({ authorize_url: "/?feed=linked", expires_in: 600 });
    }
  }
  if (path === "/anomaly/matches" && method === "GET") return ok(st.matches.map(view));
  const m = /^\/anomaly\/matches\/([^/]+)\/(consent|connect-data)$/.exec(path);
  if (m && method === "POST") {
    const x = st.matches.find((y) => y.match_id === m[1]);
    if (!x) return err(404, "match not found");
    if (m[2] === "consent") {
      x.my_consent = Boolean(b.consent);
      if (x.my_consent && x.other_consented) x.status = "introduced";
      return ok(view(x));
    }
    if (x.status !== "introduced") return err(409, "both sides must consent first");
    return ok({ connect_request: { to_user_id: "u_grace", message: "We both logged a similar unexplained result in the Anomaly Drawer." } });
  }
  return { hit: false };
}
