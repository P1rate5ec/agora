"use client";
import { useEffect, useState, type ReactNode } from "react";
import { chat, type ChatAccount, type ChatConversation, type ChatOverview } from "@/lib/api/chat";
import { useApi } from "@/lib/useApi";
import { config } from "@/lib/config";
import { conversationKey, openHref } from "@/lib/chatLinks";
import { ChatPreviewCard, isMuted } from "./ChatPreviewCard";
import { ChatPrivacyNote } from "./ChatPrivacyNote";
import { Glyph } from "./Glyph";
import { ActionItem, ActionSheet, EmptyState, ErrorState, IconButton, PullToRefresh, Skeleton, TabPanel, Tabs, toast } from "./kit";
import "@/styles/chats.css";
import { MoreIcon } from "./kit/Buttons";

/** Chat account set-up state: pending / failed with retry. Nothing is shown when the account is ready. */
export function ChatSetupStatus({ account, onRetried }: { account: ChatAccount; onRetried: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  if (account.status === "ready") return null;
  async function retry() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await chat.retry();
      setMsg(r.account.queued || r.channels_requeued ? "Retrying now. This can take a minute."
        : r.account.retry_after ? `Please wait ${r.account.retry_after} seconds before trying again.` : "Nothing to retry.");
      onRetried();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not retry");
    } finally {
      setBusy(false);
    }
  }
  const text = account.status === "failed" ? "We could not set up your chat account yet."
    : account.status === "pending" ? "Your chat account is being set up. Conversations appear here when it is ready."
      : "Chat is not available for this account.";
  return (
    <div className={`alert${account.status === "failed" ? " alert-error" : ""}`} role="status" data-testid="chat-setup">
      <p style={{ margin: 0 }}>{text}</p>
      {account.can_retry && <button type="button" className="btn btn-sm" onClick={retry} disabled={busy}>{busy ? "Retrying…" : "Retry set-up"}</button>}
      {msg && <p className="small" style={{ margin: "4px 0 0" }}>{msg}</p>}
    </div>
  );
}

export type ChatTab = "all" | "dm" | "group" | "muted";
/** Extra content for a tab, given that tab's conversations (already filtered by the search text) and the text. */
export type TabExtra = (conversations: ChatConversation[], query: string) => ReactNode;

function matches(c: ChatConversation, q: string): boolean {
  if (!q) return true;
  const hay = `${c.title} ${c.last_message?.preview ?? ""} ${c.last_message?.sender_name ?? ""} ${c.last_message?.topic ?? ""}`;
  return hay.toLowerCase().includes(q.toLowerCase());
}

/** Kept for imports from here; the icon lives in the kit. */
export { MoreIcon };

/** Recent conversations (groups + DMs) as a messenger inbox: search, Direct / Groups tabs, previews, unread counts and
 * exact deep links. `focus` = a conversation id to land on (from a notification or another screen: `/chats?c=<id>`).
 * `groupsTab` replaces the plain rows of the Groups tab (the page lists every group there); `directExtra` adds rows
 * under the Direct tab (connections without a conversation yet). `intro` renders right under the tabs (S2: on phones
 * the tabs come first, directly under the top bar). `menu` adds rows to the overflow sheet next to the search field
 * (given a function that closes it). `current` = the key (lib/chatLinks conversationKey) of the conversation open next to
 * the list, `me` the member's own chat id (it is left out of that key). Layout (M6): tabs, then one row with search + overflow, then the meta line
 * (privacy chip, "Mark all read" on the right, S6), then the first conversation. Muted chats (M9) never count. */
export function ChatList({ focus, current: openKey, me, onLoaded, groupsTab, directExtra, intro, menu }: {
  focus?: string | null; current?: string | null; me?: string | null; onLoaded?: (conversations: ChatConversation[]) => void;
  groupsTab?: TabExtra; directExtra?: TabExtra; intro?: ReactNode; menu?: (close: () => void) => ReactNode;
}) {
  const ov = useApi(() => chat.conversations());
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<ChatTab>("all");
  const [q, setQ] = useState("");
  const [more, setMore] = useState(false);
  const data = ov.data;
  const focusMissing = Boolean(focus && data && !data.conversations.some((c) => c.conversation_id === focus));
  const extra = useApi(() => (focusMissing && focus ? chat.conversation(focus).then((r) => r.conversation).catch(() => null)
    : Promise.resolve(null)), [focusMissing, focus]);

  useEffect(() => {
    if (!focus || !data) return;
    const el = document.querySelector<HTMLElement>(`[data-conversation="${CSS.escape(focus)}"]`);
    el?.focus();
    el?.scrollIntoView?.({ block: "center" });
  }, [focus, data, extra.data]);

  function opened(c: ChatConversation) {
    if (!data || !c.last_message || c.unread === 0) return;
    const conversations = data.conversations.map((x) => (x.conversation_id === c.conversation_id ? { ...x, unread: 0, unread_capped: false } : x));
    ov.setData({ ...data, conversations, total_unread: conversations.reduce((n, x) => n + x.unread, 0) });
    chat.markRead(c.conversation_id, c.last_message.id).catch(() => {
      setError("Could not save that you read this conversation. It may show as unread again.");
      ov.reload();
    });
  }
  // The conversation open next to the list is being read: clear its count, also when the member moved to it in the chat.
  const beside = openKey ? data?.conversations.find((c) => conversationKey(c.narrow, me) === openKey) : undefined;
  const loaded = data?.conversations;
  useEffect(() => { if (loaded) onLoaded?.(loaded); }, [loaded, onLoaded]);
  useEffect(() => {
    if (beside && document.visibilityState === "visible") opened(beside);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `opened` is a new function every render
  }, [beside?.conversation_id, beside?.last_message?.id, beside?.unread]);
  async function readAll() {
    if (!data) return;
    const before: ChatOverview = data;
    setError(null);
    ov.setData({ ...data, total_unread: 0, conversations: data.conversations.map((c) => ({ ...c, unread: 0, unread_capped: false })) });
    try {
      await chat.readAll();
      toast({ message: "All conversations marked read", tone: "success" });
    } catch (e) {
      ov.setData(before);
      setError(e instanceof Error ? e.message : "Could not mark everything read");
    }
  }
  const refresh = () => chat.conversations().then(ov.setData).catch((e: unknown) => {
    toast({ message: e instanceof Error ? e.message : "Could not refresh", tone: "error" });
  });

  const all = data ? [...(extra.data ? [extra.data] : []), ...data.conversations] : [];
  const shown = all.filter((c) => matches(c, q.trim()));
  const dms = shown.filter((c) => c.kind === "dm");
  const grps = shown.filter((c) => c.kind === "group");
  const muted = shown.filter(isMuted);
  const anyMuted = all.some(isMuted);
  // Tab badges count conversations with unread messages in that tab's own list; muted chats never count.
  const unreadIn = (list: ChatConversation[]) => list.reduce((n, c) => n + (c.unread && !isMuted(c) ? 1 : 0), 0);
  const anyUnread = all.some((c) => c.unread > 0);
  const current = tab === "muted" && !anyMuted ? "all" : tab;
  const rows = (list: ChatConversation[]) => (
    <ul className="inbox" aria-label="Conversations">
      {list.map((c) => <li key={c.conversation_id}><ChatPreviewCard c={c} focused={c.conversation_id === focus}
        current={Boolean(openKey) && conversationKey(c.narrow, me) === openKey} onOpen={opened} /></li>)}
    </ul>
  );
  const noMatch = <EmptyState compact glyph="search" title="No conversation matches" text={`Nothing found for “${q.trim()}”.`}
    actions={[{ label: "Clear search", onClick: () => setQ("") }]} />;
  const close = () => setMore(false);

  return (
    <section aria-labelledby="recent-h" aria-busy={ov.fetching}>
      <h2 id="recent-h" className="sr-only">Recent conversations</h2>
      <Tabs base="chats" label="Conversations" value={current} onChange={(v) => setTab(v as ChatTab)} sticky items={[
        { id: "all", label: "All", count: data ? unreadIn(shown) : undefined },
        { id: "dm", label: "Direct", count: data ? unreadIn(dms) : undefined },
        { id: "group", label: "Groups", count: data ? unreadIn(grps) : undefined },
        ...(anyMuted ? [{ id: "muted", label: "Muted" }] : []),
      ]} />
      {intro}
      <div className="inbox-tools">
        <form role="search" className="inbox-search" onSubmit={(e) => e.preventDefault()}>
          <Glyph k="search" size="sm" />
          <label htmlFor="chat-q" className="sr-only">Search conversations</label>
          <input id="chat-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search chats" autoComplete="off" />
        </form>
        <IconButton label="More chat actions" icon={MoreIcon} aria-haspopup="dialog" onClick={() => setMore(true)} />
      </div>
      <div className="inbox-meta">
        <ChatPrivacyNote compact />
        <button type="button" className="btn btn-sm btn-ghost inbox-meta-act" onClick={readAll} disabled={!anyUnread}>Mark all read</button>
      </div>
      <ActionSheet open={more} onClose={close} title="Chats">
        {menu?.(close)}
        <ActionItem glyph="again" onClick={() => { close(); void ov.reload(); }}>Refresh</ActionItem>
        <ActionItem glyph="open" onClick={() => { close(); window.open(`${config.chatUrl}/#inbox`, "_blank", "noreferrer"); }}
          hint="opens in a new tab">All chats in a new tab</ActionItem>
        {config.chatEmbed && !openKey && <ActionItem glyph="talk" href={openHref(`${config.chatUrl}/#inbox`)}>All chats in one view</ActionItem>}
      </ActionSheet>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      {ov.loading && <Skeleton variant="row" count={5} />}
      {ov.error && !data && <ErrorState message={`Could not load your conversations: ${ov.error}`} onRetry={ov.reload} />}
      {data && <ChatSetupStatus account={data.account} onRetried={ov.reload} />}
      {data?.engine === "unreachable" && (
        <ErrorState compact message="Chat is not answering right now, so previews and unread counts are missing." onRetry={ov.reload} />
      )}
      {data && (
        <PullToRefresh onRefresh={refresh}>
          <TabPanel base="chats" id={current}>
            {current === "all" && (all.length === 0 && data.account.status === "ready"
              ? <EmptyState glyph="talk" title="No conversations yet" text="Start a group, or connect with someone to message them directly."
                  actions={[{ label: "Discover people", href: "/discover" }, { label: "Find a group", href: "/groups/explore" }]} />
              : shown.length === 0 && q.trim() ? noMatch : rows(shown))}
            {current === "dm" && (<>
              {dms.length > 0 ? rows(dms) : !directExtra && <EmptyState compact glyph="person" title="No direct messages"
                text="Direct messages open with people who accepted your connect request." actions={[{ label: "Discover people", href: "/discover" }]} />}
              {directExtra?.(dms, q.trim())}
            </>)}
            {current === "group" && (groupsTab ? groupsTab(grps, q.trim())
              : grps.length > 0 ? rows(grps) : <EmptyState compact glyph="group" title="No group chats" actions={[{ label: "Find a group", href: "/groups/explore" }]} />)}
            {current === "muted" && (muted.length > 0 ? rows(muted) : noMatch)}
          </TabPanel>
        </PullToRefresh>
      )}
    </section>
  );
}
