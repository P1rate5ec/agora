/**
 * Deep links into the chat web app (NEXT_PUBLIC_CHAT_URL). Chat narrows use a hash fragment. The API gives engine ids:
 * a group's `chat_channel_id` and a connection's `conversation_id` ("dm:<id>,<id>,..." = the people in the intro chat,
 * including the bot that opened it). Anything else falls back to the chat inbox.
 */
import { config } from "./config";

export function channelUrl(channelId: string | number): string {
  return `${config.chatUrl}/#narrow/channel/${encodeURIComponent(String(channelId))}`;
}

export function dmUrl(conversationId: string | null | undefined): string {
  const m = /^dm:(\d+(?:,\d+)*)$/.exec(conversationId ?? "");
  if (m) return `${config.chatUrl}/#narrow/dm/${m[1]}-${m[1]!.split(",").length > 2 ? "group" : "dm"}`;
  // older narrow form "dm/<id>-<slug>"
  if (conversationId?.startsWith("dm/")) return `${config.chatUrl}/#narrow/${conversationId.split("/").map(encodeURIComponent).join("/")}`;
  return `${config.chatUrl}/#inbox`;
}

/** Absolute link for a narrow from the chat API (`#narrow/...`): the server's `url` when it knows the public chat
 * URL, else this app's chat URL. Anything that is not a narrow falls back to the chat inbox. */
export function narrowUrl(narrow: string | null | undefined, url?: string | null): string {
  if (url && /^https?:\/\//.test(url)) return url;
  if (narrow && narrow.startsWith("#narrow/")) return `${config.chatUrl}/${narrow}`;
  return `${config.chatUrl}/#inbox`;
}

/** The Agora route that lands on one conversation in the Chats list (notifications and other entries use it). */
export function chatsHref(conversationId: string | null | undefined): string {
  return conversationId ? `/chats?c=${encodeURIComponent(conversationId)}` : "/chats";
}

/* ---- Chats inside Agora (config.chatEmbed): /chats/open?at=<place>, where a place is the hash route without "#". ---- */

const PLACE = /^(?:narrow\/[^\s"'<>\\]{1,900}|inbox|recent|feed)$/;

/** The place a chat link leads to (`narrow/channel/31-name`, `inbox`), or null when it is not a chat link. */
export function placeOf(url: string | null | undefined): string | null {
  const at = (url ?? "").split("#")[1] ?? "";
  return PLACE.test(at) ? at : null;
}
/** A place from the address bar or from the frame; anything unexpected is the inbox. */
export function safePlace(at: string | null | undefined): string {
  return at && PLACE.test(at) ? at : "inbox";
}
export function placeUrl(place: string): string {
  return `${config.chatUrl}/#${safePlace(place)}`;
}
/** The Agora route that shows a chat link inside Agora. */
export function openHref(url: string): string {
  return `/chats/open?at=${encodeURIComponent(safePlace(placeOf(url)))}`;
}

/** Which conversation a place is in, whatever its topic, message or slug: "channel:31" or "dm:12,99" (ids sorted; `me`,
 * the member's own chat id, is left out, as the chat app does in its own addresses). */
export function conversationKey(place: string | null | undefined, me?: string | null): string | null {
  const at = (place ?? "").replace(/^#/, "");
  const ch = /^narrow\/(?:channel|stream)\/(\d+)/.exec(at);
  if (ch) return `channel:${ch[1]}`;
  const dm = /^narrow\/(?:dm|pm-with)\/(\d+(?:,\d+)*)/.exec(at);
  if (!dm) return null;
  const all = dm[1]!.split(",").sort((a, b) => Number(a) - Number(b));
  const others = all.filter((id) => id !== me);
  return `dm:${(others.length ? others : all).join(",")}`;
}
