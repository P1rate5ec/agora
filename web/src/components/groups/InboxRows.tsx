"use client";
// Rows for the Groups and Direct tabs of the Chats inbox: every group I am in (with its chat's preview and unread
// count when there is one) and the connections I can message but have not yet.
import Link from "next/link";
import type { ChatConversation } from "@/lib/api/chat";
import type { AiPolicy, Group } from "@/lib/api/groups";
import type { Connection } from "@/lib/api/requests";
import type { ApiState } from "@/lib/useApi";
import { dmUrl } from "@/lib/chatLinks";
import { Avatar, EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { shortTime, unreadLabel } from "@/components/ChatPreviewCard";
import "@/styles/chats.css";

export const AI_POLICY_CHIP: Record<AiPolicy, { text: string; cls: string }> = {
  humans_only: { text: "Humans only", cls: "chip chip-human" },
  read: { text: "AI agents read only", cls: "chip chip-ai" },
  post: { text: "AI agents may post", cls: "chip chip-ai" },
};

export function members(n: number): string {
  return `${n} ${n === 1 ? "member" : "members"}`;
}

export function YourGroupRows({ state, conversations, query, agentsOn, onNew }: {
  state: ApiState<Group[]>; conversations: ChatConversation[]; query: string; agentsOn: boolean; onNew: () => void;
}) {
  if (state.error) return <ErrorState compact message={`Could not load your groups: ${state.error}`} onRetry={state.reload} />;
  if (state.loading || !state.data) return <Skeleton variant="row" count={3} />;
  const q = query.toLowerCase();
  const list = state.data.filter((g) => !q || `${g.name} ${g.description}`.toLowerCase().includes(q));
  if (state.data.length === 0) {
    return <EmptyState glyph="group" title="You are not in any groups yet" text="Start one with people you are connected with, or join an existing group."
      actions={[{ label: "New group", onClick: onNew }, { label: "Browse groups", href: "/groups/explore" }]} />;
  }
  if (list.length === 0) return <EmptyState compact glyph="search" title="No group matches" text={`Nothing found for “${query}”.`} />;
  return (
    <ul className="inbox" aria-label="Your groups">
      {list.map((g) => {
        const c = conversations.find((x) => x.group_id === g.id);
        const last = c?.last_message;
        const titleId = `grp-${g.id.replace(/[^A-Za-z0-9_-]/g, "_")}`;
        const chip = AI_POLICY_CHIP[g.ai_policy];
        return (
          <li key={g.id}>
            <article className={`inbox-row${c?.unread ? " unread" : ""}`} aria-labelledby={titleId}>
              <span className="inbox-av"><Avatar name={g.name} size="lg" shape="square" /></span>
              <div className="inbox-main">
                <div className="inbox-top">
                  <h3 id={titleId} className="inbox-name">{g.name}</h3>
                  {last?.at && <time className="inbox-time" dateTime={last.at}>{shortTime(last.at)}</time>}
                </div>
                <div className="inbox-bottom">
                  <p className="inbox-preview">
                    {last?.preview && last.hidden !== "blocked" ? <><span className="inbox-who">{last.sender_is_me ? "You" : last.sender_name}: </span>{last.preview}</>
                      : g.description || "No messages yet"}
                  </p>
                  {c && c.unread > 0 && <span className="inbox-badge">{unreadLabel(c)}<span className="sr-only"> unread</span></span>}
                </div>
                <p className="inbox-sub">
                  {members(g.member_count)}{g.my_role === "admin" ? " · admin" : ""}
                  {agentsOn && <> · <span className={chip.cls}>{chip.text}</span></>}
                </p>
              </div>
              <span className="inbox-chev" aria-hidden="true">›</span>
              <Link className="inbox-hit" href={`/chats/${encodeURIComponent(g.id)}`}><span className="sr-only">Open group: {g.name}</span></Link>
            </article>
          </li>
        );
      })}
    </ul>
  );
}

export function ConnectionRows({ state, conversations, query }: { state: ApiState<Connection[]>; conversations: ChatConversation[]; query: string }) {
  if (state.error) return <ErrorState compact message={`Could not load your connections: ${state.error}`} onRetry={state.reload} />;
  if (state.loading || !state.data) return <Skeleton variant="row" count={2} />;
  const talked = new Set(conversations.flatMap((c) => c.user_ids));
  const q = query.toLowerCase();
  const list = state.data.filter((c) => !talked.has(c.user_id) && (!q || c.display_name.toLowerCase().includes(q)));
  if (!list.length) {
    return conversations.length ? null : <EmptyState compact glyph="person" title="No direct messages yet"
      text="Direct messages open with people who accepted your connect request." actions={[{ label: "Discover people", href: "/discover" }]} />;
  }
  return (
    <section className="inbox-section" aria-labelledby="conns-h">
      <h2 id="conns-h">People you can message</h2>
      <p className="small muted">Like group chat, direct messages are not end-to-end encrypted.</p>
      <ul className="inbox" aria-label="People you can message">
        {list.map((c) => (
          <li key={c.user_id}>
            <article className="inbox-row" aria-labelledby={`cn-${c.user_id}`}>
              <Link className="inbox-av" href={`/profile/${encodeURIComponent(c.user_id)}`} >
                <Avatar name={c.display_name} userId={c.user_id} size="lg" />
                <span className="sr-only">Profile: {c.display_name}</span>
              </Link>
              <div className="inbox-main">
                <h3 id={`cn-${c.user_id}`} className="inbox-name">{c.display_name}</h3>
                <p className="inbox-preview">Say hello</p>
              </div>
              <span className="inbox-chev" aria-hidden="true">›</span>
              <a className="inbox-hit" href={dmUrl(c.conversation_id)} target="_blank" rel="noreferrer">
                <span className="sr-only">Message {c.display_name}</span>
              </a>
            </article>
          </li>
        ))}
      </ul>
    </section>
  );
}
