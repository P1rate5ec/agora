/** Mock of the Home interaction routes (services/agora/modules/feed/router.py: likes, reposts, bookmarks, replies,
 * threads, photos). Works on the shared mock timeline so a like shows on Home and in the thread alike. */
import type { FeedMedia, FeedPrefs, FeedStatus } from "../feed";
import { MOCK_HIDDEN_AUTHOR, followingArchive, forYouArchive, seedReplies } from "./feedfixtures";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const miss: Res = { hit: false };

type Prefs = Pick<FeedPrefs, "home_default" | "personalize" | "learn_from_activity" | "recommendable">;
interface St {
  bookmarks: string[]; media: Record<string, FeedMedia>; extra: FeedStatus[]; failNext: string | null;
  prefs: Prefs; signals: Record<string, "less" | "more">; ranker: "classic" | "personal";
  /** Older pages (feedfixtures.ts) and the people this member follows. */
  archive: FeedStatus[]; fyArchive: FeedStatus[]; seeds: FeedStatus[]; follows: Set<string>; fySnapshot: number; fyOrder: string[];
}
const fresh = (): St => ({ bookmarks: [], media: {}, extra: [], failNext: null, signals: {}, ranker: "personal",
  prefs: { home_default: "following", personalize: true, learn_from_activity: false, recommendable: true },
  archive: followingArchive(), fyArchive: forYouArchive(), seeds: seedReplies(), follows: new Set(["u_lin", "u_kwame"]), fySnapshot: 0, fyOrder: [] });
/** The mock engine pages in sixes (the real one in up to 40s), so paging shows with a handful of fixtures. */
const PAGE = 6;
let st = fresh();
export function resetFeedSocial(): void {
  st = fresh();
}
/** Tests: make the next interaction of this kind fail (like, repost, bookmark, reply, media, post). */
export function failNextFeedAction(kind: string | null): void {
  st.failNext = kind;
}
/** Tests: which ranker the mock server runs ("classic" = no explanations, as on a server without the switch). */
export function setMockRanker(ranker: "classic" | "personal"): void {
  st.ranker = ranker;
}
function failing(kind: string): boolean {
  if (st.failNext !== kind) return false;
  st.failNext = null;
  return true;
}

const ORDER = ["public", "unlisted", "private", "direct"] as const;
const b0 = (body: unknown) => (body ?? {}) as Record<string, unknown>;

export function feedSocialMock(lists: { timeline: FeedStatus[]; forYou: FeedStatus[]; blocks?: string[] }, method: string, path: string,
  body: unknown, me: string, author: { user_id: string; display_name: string }, query: Record<string, unknown> = {}): Res {
  const all = () => [...lists.timeline, ...lists.forYou, ...st.archive, ...st.fyArchive, ...st.seeds, ...st.extra];
  const find = (id: string) => all().filter((s) => s.id === id);
  // Like the API (feed/interactions.py decorate): every item says whether it is the viewer's own (review M1).
  const view = (s: FeedStatus): FeedStatus => ({ ...s, bookmarked: st.bookmarks.includes(s.id), mine: s.account_id === `m_${me}` });
  /** What the API drops for this viewer after paging: blocked authors and (in the mock) one "muted" author. */
  const visible = (s: FeedStatus) => !s.author || (s.author.user_id !== MOCK_HIDDEN_AUTHOR && !(lists.blocks ?? []).includes(s.author.user_id));
  const limit = Math.min(Math.max(Number(query.limit ?? b0(body).limit ?? 40) || 40, 1), 40, PAGE);
  const state = (s: FeedStatus) => ({ status_id: s.id, favourited: !!s.favourited, reblogged: !!s.reblogged,
    bookmarked: st.bookmarks.includes(s.id), favourites: s.favourites ?? 0, reblogs: s.reblogs ?? 0, replies: s.replies ?? 0 });
  const b = (body ?? {}) as Record<string, unknown>;

  // ---- Home, paged like services/agora/modules/feed/paging.py: the cursor is the last RAW item's id, taken before
  // hidden posts are dropped, so a page can come back short or empty while `next_max_id` is still set.
  if (path === "/feed/home" && method === "GET") {
    const raw = [...lists.timeline, ...st.archive];
    const maxId = query.max_id ? String(query.max_id) : null;
    const start = maxId ? raw.findIndex((s) => (s.timeline_id ?? s.id) === maxId) + 1 : 0;
    const page = start > 0 || !maxId ? raw.slice(start, start + limit) : [];
    const last = page[page.length - 1];
    return ok({ items: page.filter(visible).map(view), feed_linked: true, next_max_id: last ? (last.timeline_id ?? last.id) : null });
  }
  if (path === "/feed/following" && method === "GET") {
    const ids = String(query.user_ids ?? "").split(",").filter(Boolean).slice(0, 100);
    return ok({ following: Object.fromEntries(ids.map((id) => [id, st.follows.has(id)])) });
  }
  const fo = /^\/feed\/follow\/([^/]+)$/.exec(path);
  if (fo) {
    const uid = decodeURIComponent(fo[1]!);
    if (method === "GET") return ok({ user_id: uid, following: st.follows.has(uid) });
    if (failing("follow")) return err(500, "Agora had a problem on its side. Try again in a moment.");
    if (method === "POST") { st.follows.add(uid); return ok({ following: true }); }
    if (method === "DELETE") { st.follows.delete(uid); return ok({ following: false }); }
  }

  // ---- For you (services/agora/modules/feed/foryou/routes.py)
  const prefsView = (): FeedPrefs => {
    const kinds = Object.values(st.signals);
    return { ...st.prefs, recommendable_locked: false, ranker: st.ranker,
      signals: { less: kinds.filter((k) => k === "less").length, more: kinds.filter((k) => k === "more").length, liked: 0, saved: 0 } };
  };
  if (path === "/feed/for-you" && (method === "GET" || method === "POST")) {
    const seen = new Set(((b.seen as string[]) ?? []));
    const cursor = String(query.max_id ?? b.max_id ?? "");
    let offset = 0;
    if (cursor) {
      // fy1.<snapshot>.<offset>; a cursor from an older first page has expired (410, the web starts again).
      const m = /^fy1\.(\d+)\.(\d+)$/.exec(cursor);
      if (!m || Number(m[1]) !== st.fySnapshot) return err(410, "This list changed. Reload For you to start again.");
      offset = Number(m[2]);
    } else st.fySnapshot += 1;
    let items = [...lists.forYou, ...st.fyArchive].filter((s) => st.signals[s.id] !== "less" && visible(s));
    if (st.ranker === "classic") items = items.map((s) => ({ ...s, why: undefined }));
    else if (!st.prefs.personalize) {
      items = items.map((s) => (s.why ? { ...s, why: { ...s.why, lead: s.in_network ? "following" as const : "recent" as const,
        reasons: s.why.reasons.filter((r) => !["answers", "asks", "match", "topic", "taste", "field"].includes(r.code)) } } : s));
    }
    items = [...items.filter((s) => !seen.has(s.id)), ...items.filter((s) => seen.has(s.id))];  // seen posts sink
    // Later pages read the first page's order (the snapshot), filtered again: nothing repeats, nothing is skipped.
    if (cursor) { const byId = new Map(items.map((s) => [s.id, s])); items = st.fyOrder.map((id) => byId.get(id)).filter((s): s is FeedStatus => !!s); }
    else st.fyOrder = items.map((s) => s.id);
    const end = offset + limit >= items.length;
    return ok({ items: items.slice(offset, offset + limit).map(view), feed_linked: true, ranker: st.ranker,
      next_max_id: end ? null : `fy1.${st.fySnapshot}.${offset + limit}`,
      ...(st.ranker === "personal" ? { personalized: st.prefs.personalize, cold_start: false } : {}) });
  }
  if (path === "/feed/for-you/about" && method === "GET") {
    const w: [string, number][] = [["answers", 2], ["asks", 1], ["match", 1.2], ["topic", 3], ["taste", 2], ["follow", 1.2], ["tie", 1],
      ["field", 0.6], ["fresh", 1.5], ["discussion", 0.8]];
    return ok({ mode: st.ranker, signals: w.map(([code, weight]) => ({ code, name: code, description: "", weight })),
      adjustments: ["out_of_network", "author_repeat", "redundancy", "seen", "less"].map((code) => ({ code, description: "" })),
      never_used: ["what you look at or how long (no view, click or dwell tracking)"] });
  }
  if (path === "/feed/preferences" && method === "GET") return ok(prefsView());
  if (path === "/feed/preferences" && method === "PUT") {
    if (failing("preferences")) return err(500, "Agora had a problem on its side. Try again in a moment.");
    for (const k of ["home_default", "personalize", "learn_from_activity", "recommendable"] as const) {
      if (b[k] !== undefined && b[k] !== null) (st.prefs as Record<string, unknown>)[k] = b[k];
    }
    return ok(prefsView());
  }
  if (path === "/feed/signals" && method === "DELETE") {
    const deleted = Object.keys(st.signals).length;
    st.signals = {};
    return ok({ deleted });
  }
  const fb = /^\/feed\/posts\/([^/]+)\/feedback$/.exec(path);
  if (fb) {
    const id = decodeURIComponent(fb[1]!);
    if (failing("feedback")) return err(500, "Agora had a problem on its side. Try again in a moment.");
    if (!find(id).length) return err(404, "post not found");
    if (method === "DELETE") { delete st.signals[id]; return ok({ status_id: id, feedback: null }); }
    if (b.kind !== "less" && b.kind !== "more") return err(422, "kind must be 'less' or 'more'");
    st.signals[id] = b.kind;
    return ok({ status_id: id, feedback: b.kind });
  }
  if (path === "/feed/bookmarks" && method === "GET") {
    // Paged like the API: `limit` 1-50 (default 20; the mock pages in sixes), `max_id` = the previous page's last id, null at the end.
    const savedAll = st.bookmarks.map((id) => find(id)[0]).filter((s): s is FeedStatus => !!s).reverse();
    const size = Math.min(Math.max(Number(query.limit ?? 20) || 20, 1), 50, PAGE);  // sixes, like Home here
    const maxId = query.max_id ? String(query.max_id) : null;
    const start = maxId ? savedAll.findIndex((s) => s.id === maxId) + 1 : 0;
    const page = start > 0 || !maxId ? savedAll.slice(start, start + size) : [];
    const end = start + size >= savedAll.length || page.length === 0;
    return ok({ items: page.map(view), feed_linked: true, next_max_id: end ? null : page[page.length - 1]!.id });
  }
  if (path === "/feed/media" && method === "POST") {
    if (failing("media")) return err(400, "that file is not a photo Agora can read");
    const alt = String(b.alt ?? "").trim();
    if (!alt) return err(400, "describe the photo (ALT text) so people using screen readers can follow");
    const id = `md_${Object.keys(st.media).length + 1}`;
    st.media[id] = { id, type: "image", url: "data:image/gif;base64,R0lGODlhAQABAAAAACw=", preview_url: "data:image/gif;base64,R0lGODlhAQABAAAAACw=", description: alt };
    return ok({ ...st.media[id], processing: false });
  }
  const m = /^\/feed\/posts\/([^/]+)(?:\/(like|repost|bookmark|replies))?$/.exec(path);
  if (!m) return miss;
  const [, id, verb] = m;
  const targets = find(id!);
  if (!verb && method === "GET") {
    const s = targets[0];
    if (!s) return err(404, "post not found");
    const ancestors: FeedStatus[] = [];
    let p = s.in_reply_to_id ? find(s.in_reply_to_id)[0] : undefined;
    while (p) { ancestors.unshift(view(p)); p = p.in_reply_to_id ? find(p.in_reply_to_id)[0] : undefined; }
    const descendants: FeedStatus[] = [];
    const todo = [s.id];
    while (todo.length) {
      const pid = todo.shift();
      for (const x of [...st.seeds, ...st.extra]) if (x.in_reply_to_id === pid) { if (visible(x)) descendants.push(view(x)); todo.push(x.id); }
    }
    return ok({ status: view(s), ancestors, descendants });
  }
  if (!verb && method === "DELETE") {
    const s = targets[0];
    if (!s) return err(404, "post not found");
    if (s.account_id !== `m_${me}`) return err(403, "you can only delete your own posts");
    lists.timeline.splice(0, lists.timeline.length, ...lists.timeline.filter((x) => x.id !== id));
    st.extra = st.extra.filter((x) => x.id !== id);
    st.archive = st.archive.filter((x) => x.id !== id);
    return ok({ deleted: true });
  }
  if (!targets.length) return err(404, "post not found");
  if (verb === "replies" && method === "POST") {
    if (failing("reply")) return err(400, "Agora had a problem on its side. Try again in a moment.");
    const parent = targets[0]!;
    const want = (b.visibility as FeedStatus["visibility"]) ?? "public";
    const vis = ORDER[Math.max(ORDER.indexOf(want), ORDER.indexOf(parent.visibility ?? "public"))];
    const nid = `s_reply${st.extra.length + 1}`;
    st.extra.push({ id: nid, account_id: `m_${me}`, text: String(b.text ?? ""), created_at: new Date().toISOString(), replies: 0,
      reblogs: 0, favourites: 0, url: null, author, in_reply_to_id: parent.id, visibility: vis,
      spoiler_text: String(b.spoiler_text ?? ""), media: ((b.media_ids as string[]) ?? []).map((x) => st.media[x]!).filter(Boolean) });
    for (const t of targets) t.replies = (t.replies ?? 0) + 1;
    return ok({ status_id: nid, visibility: vis, in_reply_to: parent.id });
  }
  const on = method === "POST";
  if (verb === "like") {
    if (failing("like")) return err(500, "Agora had a problem on its side. Try again in a moment.");
    for (const t of targets) { if (!!t.favourited !== on) t.favourites = Math.max(0, (t.favourites ?? 0) + (on ? 1 : -1)); t.favourited = on; }
    return ok(state(targets[0]!));
  }
  if (verb === "repost") {
    if (failing("repost")) return err(500, "Agora had a problem on its side. Try again in a moment.");
    if (on && (targets[0]!.visibility ?? "public") !== "public" && targets[0]!.visibility !== "unlisted") return err(400, "only public posts can be reposted");
    for (const t of targets) { if (!!t.reblogged !== on) t.reblogs = Math.max(0, (t.reblogs ?? 0) + (on ? 1 : -1)); t.reblogged = on; }
    return ok(state(targets[0]!));
  }
  if (verb === "bookmark") {
    if (failing("bookmark")) return err(500, "Agora had a problem on its side. Try again in a moment.");
    st.bookmarks = st.bookmarks.filter((x) => x !== id);
    if (on) st.bookmarks.push(id!);
    return ok(state(targets[0]!));
  }
  return miss;
}

/** POST /feed/posts with photos, content warning and audience. */
export function mockCompose(timeline: FeedStatus[], body: unknown, me: string, author: { user_id: string; display_name: string }): { status_id: string; visibility: string; status: FeedStatus } {
  const b = (body ?? {}) as Record<string, unknown>;
  if (failing("post")) throw Object.assign(new Error("Agora had a problem on its side. Try again in a moment."), { status: 500 });
  const id = `s_new${timeline.length + 1}`;
  const visibility = (b.visibility as string) ?? "public";
  timeline.unshift({ id, account_id: `m_${me}`, text: String(b.text ?? ""), created_at: new Date().toISOString(), replies: 0,
    reblogs: 0, favourites: 0, url: null, author, visibility: visibility as FeedStatus["visibility"], mine: true,
    spoiler_text: String(b.spoiler_text ?? ""), media: ((b.media_ids as string[]) ?? []).map((x) => st.media[x]!).filter(Boolean) });
  return { status_id: id, visibility, status: { ...timeline[0]! } };
}
