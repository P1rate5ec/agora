/**
 * Group invite links (audit Kimi M10). A member shares `<origin>/join/<group id>` instead of a raw id; the join form
 * also accepts a pasted group page link (`/chats/<id>`), a `?group=<id>` link, a bare id (the old path) or a group
 * name, which is looked up with the groups search (only groups the search shows the member: discoverable, open ones).
 * Joining by link still sends a join request that a group admin approves; the link grants nothing by itself.
 */
export type GroupRef = { kind: "id"; id: string } | { kind: "name"; q: string } | { kind: "empty" };

/** Server ids are 32 hex characters (core/ids.py); prefixed ids (`g_...`, `grp_...`) are accepted too. */
const ID_RE = /^(?:[0-9a-f]{32}|[a-z]{1,8}_[A-Za-z0-9_-]{2,64})$/i;
const PATH_RE = /\/(?:join|chats)\/([^/?#\s]+)/;

export function looksLikeGroupId(s: string): boolean {
  return ID_RE.test(s);
}

export function parseGroupRef(input: string): GroupRef {
  const s = input.trim();
  if (!s) return { kind: "empty" };
  if (/^(https?:\/\/|\/)/i.test(s) || /^[\w.-]+\.[a-z]{2,}\//i.test(s)) {
    let url: URL | null = null;
    try {
      url = new URL(/^https?:\/\//i.test(s) ? s : s.startsWith("/") ? `https://x${s}` : `https://${s}`);
    } catch {
      url = null;
    }
    if (url) {
      const m = PATH_RE.exec(url.pathname);
      const id = m ? decodeURIComponent(m[1]!) : url.searchParams.get("group");
      if (id) return { kind: "id", id };
    }
  }
  if (looksLikeGroupId(s)) return { kind: "id", id: s };
  return { kind: "name", q: s };
}

/** The link a member shares: `<origin>/join/<id>`. */
export function groupJoinLink(groupId: string, origin = typeof window !== "undefined" ? window.location.origin : ""): string {
  return `${origin}/join/${encodeURIComponent(groupId)}`;
}
