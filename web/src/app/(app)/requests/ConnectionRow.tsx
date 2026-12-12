"use client";
import Link from "next/link";
import type { Connection } from "@/lib/api/requests";
import { chatsHref } from "@/lib/chatLinks";
import { Avatar } from "@/components/kit";

/** One connection: the whole row opens their profile; "Message" opens the private chat (the same word as everywhere). */
export function ConnectionRow({ c }: { c: Connection }) {
  return (
    <li className="rq-conn">
      <Avatar name={c.display_name} userId={c.user_id} size="md" />
      <div className="rq-who">
        <Link href={`/profile/${encodeURIComponent(c.user_id)}`} className="rq-conn-name">{c.display_name}</Link>
        <span className="rq-time">{c.conversation_id ? "Connected · private chat open" : "Connected"}</span>
      </div>
      <Link href={chatsHref(c.conversation_id)} className="btn btn-sm rq-conn-msg" aria-label={`Message ${c.display_name}`}>Message</Link>
    </li>
  );
}
