"use client";
import Link from "next/link";
import type { ChatConversation } from "@/lib/api/chat";
import { narrowUrl } from "@/lib/chatLinks";
import { Avatar } from "./kit";
import "@/styles/chats.css";

const MEMBERSHIP_NOTE: Record<string, string> = {
  pending: "Adding you to this chat…",
  failed: "Could not add you to this chat yet",
  unavailable: "Chat unavailable",
};

/** "3 min ago" style time; the exact time stays in the title and the dateTime attribute. */
export function relativeTime(iso: string, now = Date.now()): string {
  const s = Math.round((new Date(iso).getTime() - now) / 1000);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  const abs = Math.abs(s);
  if (abs < 60) return rtf.format(s, "second");
  if (abs < 3600) return rtf.format(Math.round(s / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(s / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(s / 86400), "day");
  return new Date(iso).toLocaleDateString();
}

/** Inbox-style short time: "now", "12m", "3h", "Yesterday", a weekday within a week, else a short date. */
export function shortTime(iso: string, now = Date.now()): string {
  const t = new Date(iso);
  const s = Math.max(0, Math.round((now - t.getTime()) / 1000));
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  const today = new Date(now);
  const sameDay = t.toDateString() === today.toDateString();
  if (sameDay || s < 6 * 3600) return `${Math.floor(s / 3600)}h`;
  const y = new Date(now - 86400_000);
  if (t.toDateString() === y.toDateString()) return "Yesterday";
  if (s < 6 * 86400) return t.toLocaleDateString(undefined, { weekday: "short" });
  return t.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(t.getFullYear() !== today.getFullYear() ? { year: "2-digit" } : {}) });
}

export function unreadLabel(c: Pick<ChatConversation, "unread" | "unread_capped">): string {
  return `${c.unread}${c.unread_capped ? "+" : ""}`;
}

/** The API has no mute flag yet (backend request); rows show it as soon as a `muted: true` field arrives. */
export function isMuted(c: ChatConversation): boolean {
  return (c as unknown as Record<string, unknown>).muted === true;
}

/** Where the avatar leads: the group's page, or the person's profile in a one-to-one chat. */
function detailsHref(c: ChatConversation): { href: string; label: string } | null {
  if (c.kind === "group" && c.group_id) return { href: `/chats/${encodeURIComponent(c.group_id)}`, label: `Group details: ${c.title}` };
  if (c.kind === "dm" && c.user_ids.length === 1) return { href: `/profile/${encodeURIComponent(c.user_ids[0]!)}`, label: `Profile: ${c.title}` };
  return null;
}

/** One conversation as an inbox row: avatar (a tile for groups), name, last-message preview, short time, unread badge.
 * The whole row opens the exact conversation in the chat app; opening it marks it read (`onOpen`), so the badge stays
 * cleared after a reload or from another screen. The avatar leads to the group page or the person's profile. */
export function ChatPreviewCard({ c, focused, onOpen }: { c: ChatConversation; focused?: boolean; onOpen: (c: ChatConversation) => void }) {
  const last = c.last_message;
  const titleId = `conv-${c.conversation_id.replace(/[^A-Za-z0-9_-]/g, "_")}`;
  const ready = c.membership === "member";
  const who = last ? (last.sender_is_me ? "You" : last.sender_name) : "";
  const muted = isMuted(c);
  const details = detailsHref(c);
  const avatar = <Avatar name={c.title} size="lg" userId={c.kind === "dm" && c.user_ids.length === 1 ? c.user_ids[0] : null}
    shape={c.kind === "group" ? "square" : "round"} />;
  return (
    <article className={`inbox-row${c.unread ? " unread" : ""}${muted ? " is-muted" : ""}`} aria-labelledby={titleId}
      data-conversation={c.conversation_id} data-focused={focused ? "true" : undefined} tabIndex={focused ? -1 : undefined}>
      {details ? <Link className="inbox-av" href={details.href}>{avatar}<span className="sr-only">{details.label}</span></Link> : <span className="inbox-av">{avatar}</span>}
      <div className="inbox-main">
        <div className="inbox-top">
          <h3 id={titleId} className="inbox-name">{c.title}</h3>
          {last?.at && <time className="inbox-time" dateTime={last.at} title={new Date(last.at).toLocaleString()}>{shortTime(last.at)}</time>}
        </div>
        <div className="inbox-bottom">
          {last ? (
            <p className="inbox-preview" data-testid="chat-preview">
              {last.hidden === "blocked" ? <span>Message hidden (blocked)</span>
                : <>{who && <span className="inbox-who">{who}: </span>}<span>{last.preview}</span></>}
            </p>
          ) : (
            <p className="inbox-preview">
              {!ready ? MEMBERSHIP_NOTE[c.membership] : c.available ? "No messages yet" : "Preview unavailable right now"}
            </p>
          )}
          {c.unread > 0 && (
            <span className={`inbox-badge${muted ? " is-muted" : ""}`} >{unreadLabel(c)}<span className="sr-only"> unread{muted ? " (muted)" : ""}</span></span>
          )}
          {!ready && <span className="tag inbox-tag" role="status">{c.membership === "failed" ? "Needs retry" : "Setting up"}</span>}
        </div>
        {ready && last?.topic && c.latest_narrow && (
          <p className="inbox-sub">
            in <a href={narrowUrl(c.latest_narrow, c.latest_url)} target="_blank" rel="noreferrer" onClick={() => onOpen(c)}>{last.topic}</a>
            {muted && " · muted"}
          </p>
        )}
      </div>
      {ready && (
        <a className="inbox-hit" href={narrowUrl(c.narrow, c.url)} target="_blank" rel="noreferrer" onClick={() => onOpen(c)}>
          <span className="sr-only">Open conversation: {c.title}</span>
        </a>
      )}
    </article>
  );
}
