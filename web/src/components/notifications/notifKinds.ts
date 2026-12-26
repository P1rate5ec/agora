// Notification list helpers: a glyph per kind, a plain label per feed kind, filter tabs, Today / This week / Earlier
// groups and the actor (only the API's `actor`; never guessed).
import type { Notification } from "@/lib/api/notifications";
import { kindInfo } from "@/lib/api/notifTable";
import { GLYPHS, type GlyphName } from "@/lib/glyphs";
import { isMessageKey, type MessageKey } from "@/lib/i18n";

export type NotifFilter = "all" | "mentions" | "requests" | "groups";

export function isMention(n: Notification): boolean {
  return /mention/.test(n.kind);
}
export function isRequest(n: Notification): boolean {
  return (n.category ?? kindInfo(n.kind)?.category) === "requests" || /_request$|\.request$|invite/.test(n.kind);
}
export function isGroup(n: Notification): boolean {
  return n.kind.startsWith("group") || n.kind.startsWith("club_") || n.kind.startsWith("governance.") || typeof n.data?.group_id === "string";
}
export function matchesFilter(n: Notification, f: NotifFilter): boolean {
  return f === "all" || (f === "mentions" && isMention(n)) || (f === "requests" && isRequest(n)) || (f === "groups" && isGroup(n));
}

/** The icon for a notification kind (a meaning, never a brand icon), from the table of kinds. */
export function glyphFor(n: Pick<Notification, "kind" | "source">): GlyphName {
  const icon = kindInfo(n.kind)?.icon;
  if (icon && icon in GLYPHS) return icon as GlyphName;
  return n.source === "chat" ? "talk" : n.source === "feed" ? "voice" : "bell";
}

/** Plain labels (i18n keys) for a row without a title: feed kinds have their own, any other kind the name of its switch in
 * Settings, else the neutral "notif.kind.other"; never its raw key. */
const KIND_LABEL: Record<string, string> = {
  "feed.mention": "notif.kind.feed.mention", "feed.favourite": "notif.kind.feed.favourite", "feed.reblog": "notif.kind.feed.reblog",
  "feed.follow": "notif.kind.feed.follow", "feed.follow_request": "notif.kind.feed.follow_request", "feed.status": "notif.kind.feed.status",
  "feed.poll": "notif.kind.feed.poll", "feed.update": "notif.kind.feed.update", "feed.quote": "notif.kind.feed.quote",
  "feed.other": "notif.kind.other",
};
export function kindLabelKey(n: Pick<Notification, "kind">): MessageKey {
  const own = KIND_LABEL[n.kind];
  const key = own ?? `settings.notif.kind.${kindInfo(n.kind)?.switch}`;
  return isMessageKey(key) ? key : "notif.kind.other";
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
