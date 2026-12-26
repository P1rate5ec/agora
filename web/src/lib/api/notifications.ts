// Matches services/agora/modules/notifications/router.py (merged list: source agora | chat | feed).
import { http } from "./http";
import { safeAppPath } from "../auth/returnTo";
import { tableLink } from "./notifTable";

export interface Notification {
  id: string;
  kind: string;
  source: "agora" | "chat" | "feed";
  title: string;
  body: string;
  data: Record<string, unknown>;
  /** The page it opens for this member, null when there is none. Absent on an older API. */
  link?: string | null;
  /** One of the categories of the table of kinds. */
  category?: string;
  read: boolean;
  created_at: string;
  /** Who did it, only for kinds where naming a human is the point (connect request, accepted, group invite, chat
   * message), as the recipient may see them; null otherwise (never guess one from `data`). */
  actor?: NotificationActor | null;
}
export interface NotificationActor { user_id: string; display_name: string }
export type ChannelFlags = { in_app: boolean; push: boolean; email_digest: boolean; /** At once, only for `email_kinds`. */ email?: boolean };
export interface NotificationPrefs {
  kinds: Record<string, Partial<ChannelFlags>>;
  defaults: ChannelFlags;
  /** Kinds Agora can e-mail at once (all others: digest only). Absent on an older API. */
  email_kinds?: string[];
  /** Language of the e-mail Agora sends; null: never chosen (both languages). */
  language?: "en" | "fr" | null;
  quiet_start: string | null;
  quiet_end: string | null;
  timezone: string | null;
  push_include_body: boolean;
  /** Pause all: ISO end time, or null (see paused_indefinitely). Security notices are never paused. */
  paused_until?: string | null;
  paused_indefinitely?: boolean;
  email_include_body?: boolean;
  email_opt_out?: boolean;
  digest_every?: "daily" | "weekly";
}

/** Where a notification leads. The API answers with a page this member can open, or null (its feature is off, or there is
 * nothing to open). Without an answer (an older API) the table of kinds decides. */
export function notificationLink(n: Notification): string | null {
  if (n.link !== undefined) return safeAppPath(n.link);
  return tableLink(n.kind, n.data ?? {});
}

export const notifications = {
  list: async (unreadOnly = false) =>
    (await http.get<{ items: Notification[]; unread_count: number }>("/notifications", { unread_only: unreadOnly || undefined })).items,
  /** One page; `next_before` (null on the last page) goes back in as `before` for older items. */
  page: (before?: string | null) =>
    http.get<{ items: Notification[]; unread_count: number; next_before?: string | null }>("/notifications", { before: before ?? undefined }),
  unreadCount: async () => (await http.get<{ unread_count: number }>("/notifications/unread-count")).unread_count,
  markRead: (id: string) => http.post<Notification>(`/notifications/${encodeURIComponent(id)}/read`),
  markAllRead: () => http.post<unknown>("/notifications/read-all"),
  prefs: () => http.get<NotificationPrefs>("/notifications/preferences"),
  setPrefs: (p: Partial<Pick<NotificationPrefs, "kinds" | "quiet_start" | "quiet_end" | "timezone" | "push_include_body" | "language">>) =>
    http.put<NotificationPrefs>("/notifications/preferences", p),
};
