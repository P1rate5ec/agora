"use client";
// Rows for the Groups and Direct tabs of the Chats inbox: every group I am in (with its chat's preview and unread
// count when there is one) and the connections I can message but have not yet.
import Link from "next/link";
import type { ChatConversation } from "@/lib/api/chat";
import type { AiPolicy, Group } from "@/lib/api/groups";
import type { Connection } from "@/lib/api/requests";
import type { ApiState } from "@/lib/useApi";
import { channelUrl, dmUrl, narrowUrl } from "@/lib/chatLinks";
import { Avatar, EmptyState, ErrorState, SectionHeading, Skeleton } from "@/components/kit";
import { shortTime, unreadLabel } from "@/components/ChatPreviewCard";
import "@/styles/chats.css";

/** Plain-language AI policy badge (never the raw value). */
export const AI_POLICY_CHIP: Record<AiPolicy, { text: string; cls: string; help: string }> = {
  humans_only: { text: "Humans only", cls: "chip chip-human", help: "No AI agents take part in this group." },
  read: { text: "AI can read", cls: "chip chip-ai", help: "AI agents may read this group's chat, but not post. They are always labelled." },
  post: { text: "AI can post", cls: "chip chip-ai", help: "AI agents may read and post in this group's chat. They are always labelled." },
};
export function AiPolicyBadge({ policy }: { policy: AiPolicy | null | undefined }) {
  const chip = policy ? AI_POLICY_CHIP[policy] : undefined;
  return chip ? <span className={chip.cls} title={chip.help}>{chip.text}</span> : null;
}

/** Where a group row leads: its conversation in the chat app when there is one, else the group page. */
export function groupChatHref(g: Pick<Group, "chat_channel_id">, c?: ChatConversation): string | null {
  if (c && c.membership === "member") return narrowUrl(c.narrow, c.url);
  if (!c && g.chat_channel_id) return channelUrl(g.chat_channel_id);
  return null;
}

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
        const details = `/chats/${encodeURIComponent(g.id)}`;
        const chatHref = groupChatHref(g, c);
        return (
          <li key={g.id}>
            <article className={`inbox-row${c?.unread ? " unread" : ""}`} aria-labelledby={titleId}>
              <Link className="inbox-av" href={details}>
                <Avatar name={g.name} size="lg" kind="group" /><span className="sr-only">Group details: {g.name}</span>
              </Link>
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
                  {c && c.membership !== "member" && <span className="tag inbox-tag" role="status">{c.membership === "failed" ? "Needs retry" : "Setting up"}</span>}
                </div>
                <p className="inbox-sub">
                  {members(g.member_count)}{g.my_role === "admin" ? " · Admin" : ""}
                  {agentsOn && <> · <AiPolicyBadge policy={g.ai_policy} /></>}
                </p>
              </div>
              {chatHref ? (
                <a className="inbox-hit" href={chatHref} target="_blank" rel="noreferrer">
                  <span className="sr-only">Open chat: {g.name} (opens in a new tab)</span>
                </a>
              ) : (
                <Link className="inbox-hit" href={details}><span className="sr-only">Open group: {g.name}</span></Link>
              )}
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
      <SectionHeading id="conns-h" glyph="bond">People you can message</SectionHeading>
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
              <a className="inbox-hit" href={dmUrl(c.conversation_id)} target="_blank" rel="noreferrer">
                <span className="sr-only">Message {c.display_name} (opens in a new tab)</span>
              </a>
            </article>
          </li>
        ))}
      </ul>
    </section>
  );
}
