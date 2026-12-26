// Notification list helpers: a glyph per kind, a plain label per feed kind, filter tabs, Today / This week / Earlier
// groups and the actor (only the API's `actor`; never guessed).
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

/** The icon for a notification kind (a meaning, never a brand icon). */
export function glyphFor(n: Notification): GlyphName {
  const k = n.kind;
  if (FEED_GLYPHS[k]) return FEED_GLYPHS[k]!;
  if (isMention(n)) return "talk";
  const feature = FEATURE_GLYPHS[k.split(".")[0]!];
  if (feature) return feature;
  if (/favou?rite|like|(^|[._])star(red)?$/.test(k)) return "star";
  if (/follow/.test(k)) return "bond";
  if (k.startsWith("escrow") || /pay|payout|money/.test(k)) return "money";
  if (k.startsWith("moderation") || k.startsWith("safety") || k === "chat_safety") return "protect";
  if (k.startsWith("security") || k.startsWith("account") || k.startsWith("securemsg")) return "key";
  if (k.startsWith("governance")) return "govern";
  if (/vote/.test(k)) return "vote";
  if (isRequest(n)) return "bond";
  if (isGroup(n)) return "group";
  if (n.source === "chat") return "talk";
  if (n.source === "feed") return "voice";
  if (k.startsWith("matching") || k.startsWith("anomaly")) return "seek";
  if (k.startsWith("agents") || k.startsWith("byoagent")) return "machine";
  return "bell";
}

/** Features whose notifications share one icon and one label (settings.notif.kind.<module>). */
const FEATURE_GLYPHS: Record<string, GlyphName> = {
  agents: "machine", byoagent: "machine", bots: "machine", signedskills: "skill", ftlabs: "tune", humanhand: "hand", overmyshoulder: "shoulder",
  outsideear: "ear", securemsg: "key", anomaly: "seek", handover: "inherit",
};

/** Feed kinds (services notifications handlers: feed.<type>, feed.other for anything else). */
const FEED_GLYPHS: Record<string, GlyphName> = {
  "feed.mention": "talk", "feed.favourite": "star", "feed.reblog": "again", "feed.follow": "bond", "feed.follow_request": "bond",
  "feed.status": "voice", "feed.poll": "vote", "feed.update": "write", "feed.quote": "voice", "feed.other": "voice",
};
/** Plain labels (i18n keys) for feed kinds: used when a row has no title and as the kind's accessible name. Any other
 * kind gets the neutral "notif.kind.other" label, never its raw key. */
export const KIND_LABEL: Record<string, string> = {
  "feed.mention": "notif.kind.feed.mention", "feed.favourite": "notif.kind.feed.favourite", "feed.reblog": "notif.kind.feed.reblog",
  "feed.follow": "notif.kind.feed.follow", "feed.follow_request": "notif.kind.feed.follow_request", "feed.status": "notif.kind.feed.status",
  "feed.poll": "notif.kind.feed.poll", "feed.update": "notif.kind.feed.update", "feed.quote": "notif.kind.feed.quote",
  "feed.other": "notif.kind.other",
};
export function kindLabelKey(n: Pick<Notification, "kind">): string {
  const feature = n.kind.split(".")[0]!;
  return KIND_LABEL[n.kind] ?? (FEATURE_GLYPHS[feature] ? `settings.notif.kind.${feature}` : "notif.kind.other");
}

/** The person the notification is about: only the API's `actor` (set for kinds where naming a human is the point, as
 * the recipient may see them). Null means no avatar and no name: the row shows the kind's glyph. */
export function actorOf(n: Notification): { id: string; name: string } | null {
  const a = n.actor;
  return a && a.user_id && a.display_name ? { id: a.user_id, name: a.display_name } : null;
}

export type DayGroups = { today: Notification[]; week: Notification[]; earlier: Notification[] };
/** Splits into Today, This week (the 6 days before today) and Earlier, keeping order. */
export function byDay(items: Notification[], now = new Date()): DayGroups {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const weekStart = start - 6 * 86_400_000;
  const out: DayGroups = { today: [], week: [], earlier: [] };
  for (const n of items) {
    const t = new Date(n.created_at).getTime();
    (t >= start ? out.today : t >= weekStart ? out.week : out.earlier).push(n);
  }
  return out;
}
