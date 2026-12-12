// Notification list helpers: a glyph per kind, filter tabs, Today / Earlier groups and the actor (when the data has one).
import type { Notification } from "@/lib/api/notifications";
import type { GlyphName } from "@/lib/glyphs";

export type NotifFilter = "all" | "mentions" | "requests" | "groups";

const REQUEST_KINDS = new Set(["connect_request", "request_accepted", "group_join_request", "group_invite", "interview_rating_due"]);

export function isMention(n: Notification): boolean {
  return /mention/.test(n.kind);
}
export function isRequest(n: Notification): boolean {
  return REQUEST_KINDS.has(n.kind) || n.kind.startsWith("request.") || n.kind.startsWith("requests.") || /_request$|\.request$|invite/.test(n.kind);
}
export function isGroup(n: Notification): boolean {
  return n.kind.startsWith("group") || n.kind.startsWith("club_") || n.kind.startsWith("governance.") || typeof n.data?.group_id === "string";
}
export function matchesFilter(n: Notification, f: NotifFilter): boolean {
  return f === "all" || (f === "mentions" && isMention(n)) || (f === "requests" && isRequest(n)) || (f === "groups" && isGroup(n));
}

/** The kanji glyph for a notification kind (a meaning, never a brand icon). */
export function glyphFor(n: Notification): GlyphName {
  const k = n.kind;
  if (isMention(n)) return "ear";
  if (/favou?rite|like|star/.test(k)) return "star";
  if (/follow/.test(k)) return "bond";
  if (k.startsWith("escrow") || /pay|payout|money/.test(k)) return "money";
  if (k.startsWith("moderation") || k.startsWith("safety") || k === "chat_safety") return "protect";
  if (k.startsWith("security") || k.startsWith("account")) return "key";
  if (k.startsWith("governance")) return "govern";
  if (/vote/.test(k)) return "vote";
  if (isRequest(n)) return "bond";
  if (isGroup(n)) return "group";
  if (n.source === "chat") return "talk";
  if (n.source === "feed") return "voice";
  if (k.startsWith("matching") || k.startsWith("anomaly")) return "seek";
  if (k.startsWith("agents") || k.startsWith("byoagent")) return "machine";
  return "report";
}

/** Someone the notification is about, when its data names them (few notifiers do yet). */
export function actorOf(n: Notification): { id: string; name: string } | null {
  const d = n.data ?? {};
  const str = (v: unknown) => (typeof v === "string" && v ? v : null);
  const id = str(d.actor_id) ?? str(d.from_user_id) ?? str(d.with_user_id) ?? str(d.user_id);
  if (!id) return null;
  return { id, name: str(d.actor_name) ?? str(d.display_name) ?? n.title };
}

/** Splits into Today and Earlier, keeping order. */
export function byDay(items: Notification[], now = new Date()): { today: Notification[]; earlier: Notification[] } {
  const day = now.toDateString();
  const today: Notification[] = [];
  const earlier: Notification[] = [];
  for (const n of items) (new Date(n.created_at).toDateString() === day ? today : earlier).push(n);
  return { today, earlier };
}
