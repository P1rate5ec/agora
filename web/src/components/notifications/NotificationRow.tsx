"use client";
import { formatAbsolute } from "@/lib/format";
import Link from "next/link";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { Glyph } from "@/components/Glyph";
import { Avatar, IconButton } from "@/components/kit";
import { shortTime } from "@/components/ChatPreviewCard";
import { useT } from "@/lib/i18n";
import { actorOf, glyphFor } from "./notifKinds";
import "@/styles/chats.css";

const SOURCE_LABEL = { agora: "notif.source.agora", chat: "notif.source.chat", feed: "notif.source.feed" } as const;

/** One notification: kind glyph (or the person's avatar with the glyph as a small badge), title, a short body, source
 * and time. The whole row opens it and marks it read (`onOpen`, optimistic); unread rows carry a dot that marks read
 * without leaving. */
export function NotificationRow({ n, onOpen, onRead }: { n: Notification; onOpen: (n: Notification) => void; onRead: (n: Notification) => void }) {
  const t = useT();
  const href = notificationLink(n);
  const actor = actorOf(n);
  const k = glyphFor(n);
  return (
    <div className={`notif-row${n.read ? "" : " unread"}`} data-kind={n.kind}>
      {actor ? (
        <span className="notif-icon" style={{ background: "none" }}>
          <Avatar name={actor.name} userId={actor.id} size="md" />
          <span className="notif-kind"><Glyph k={k} size="sm" /></span>
        </span>
      ) : <span className="notif-icon"><Glyph k={k} /></span>}
      <div className="notif-main">
        <p className="notif-title" id={`nt-${n.id}`}>{n.title}{!n.read && <span className="sr-only">{t("notif.unread")}</span>}</p>
        {n.body && <p className="notif-body note-body">{n.body}</p>}
        <p className="notif-meta">
          {t(SOURCE_LABEL[n.source])} · <time dateTime={n.created_at} title={formatAbsolute(n.created_at)}>{shortTime(n.created_at)}</time>
        </p>
      </div>
      {!n.read && (
        <IconButton className="notif-dot" label={`${t("notif.markRead")}: ${n.title}`} icon={<span className="notif-dot-mark" />} onClick={() => onRead(n)} />
      )}
      {href
        ? <Link className="inbox-hit" href={href} onClick={() => onOpen(n)} aria-labelledby={`nt-${n.id}`} />
        : !n.read && <button type="button" className="inbox-hit" style={{ background: "none", border: 0 }} onClick={() => onRead(n)} tabIndex={-1} aria-hidden="true" />}
    </div>
  );
}
