"use client";
import { useEffect, useState, type ReactNode } from "react";
import { chat, type ChatAccount, type ChatConversation, type ChatOverview } from "@/lib/api/chat";
import { useApi } from "@/lib/useApi";
import { ChatPreviewCard } from "./ChatPreviewCard";
import { Glyph } from "./Glyph";
import { EmptyState, ErrorState, IconButton, PullToRefresh, Skeleton, TabPanel, Tabs, toast } from "./kit";
import "@/styles/chats.css";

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

export type ChatTab = "all" | "dm" | "group";
/** Extra content for a tab, given that tab's conversations (already filtered by the search text) and the text. */
export type TabExtra = (conversations: ChatConversation[], query: string) => ReactNode;

function matches(c: ChatConversation, q: string): boolean {
  if (!q) return true;
  const hay = `${c.title} ${c.last_message?.preview ?? ""} ${c.last_message?.sender_name ?? ""} ${c.last_message?.topic ?? ""}`;
  return hay.toLowerCase().includes(q.toLowerCase());
}

/** Recent conversations (groups + DMs) as a messenger inbox: search, Direct / Groups tabs, previews, unread counts and
 * exact deep links. `focus` = a conversation id to land on (from a notification or another screen: `/chats?c=<id>`).
 * `groupsTab` replaces the plain rows of the Groups tab (the page lists every group there); `directExtra` adds rows
 * under the Direct tab (connections without a conversation yet). */
/** `intro` renders right under the tabs (S2: on phones the tabs come first, directly under the top bar). */
export function ChatList({ focus, groupsTab, directExtra, intro }: {
  focus?: string | null; groupsTab?: TabExtra; directExtra?: TabExtra; intro?: ReactNode;
}) {
  const ov = useApi(() => chat.conversations());
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<ChatTab>("all");
  const [q, setQ] = useState("");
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
  const unreadIn = (list: ChatConversation[]) => list.reduce((n, c) => n + (c.unread ? 1 : 0), 0);
  const rows = (list: ChatConversation[]) => (
    <ul className="inbox" aria-label="Conversations">
      {list.map((c) => <li key={c.conversation_id}><ChatPreviewCard c={c} focused={c.conversation_id === focus} onOpen={opened} /></li>)}
    </ul>
  );
  const noMatch = <EmptyState compact glyph="search" title="No conversation matches" text={`Nothing found for “${q.trim()}”.`}
    actions={[{ label: "Clear search", onClick: () => setQ("") }]} />;

  return (
    <section aria-labelledby="recent-h" aria-busy={ov.fetching}>
      <h2 id="recent-h" className="sr-only">Recent conversations</h2>
      <Tabs base="chats" label="Conversations" value={tab} onChange={(v) => setTab(v as ChatTab)} sticky items={[
        { id: "all", label: "All", count: data ? unreadIn(shown) : undefined },
        { id: "dm", label: "Direct", count: data ? unreadIn(dms) : undefined },
        { id: "group", label: "Groups", count: data ? unreadIn(grps) : undefined },
      ]} />
      {intro}
      <div className="inbox-tools">
        <form role="search" className="inbox-search" onSubmit={(e) => e.preventDefault()}>
          <Glyph k="search" size="sm" />
          <label htmlFor="chat-q" className="sr-only">Search conversations</label>
          <input id="chat-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search chats" autoComplete="off" />
        </form>
        <IconButton label="Refresh conversations" icon="again" onClick={ov.reload} disabled={ov.fetching} />
      </div>
      {data && data.total_unread > 0 && (
        <div className="inbox-meta">
          <span className="unread-pill" aria-label={`${data.total_unread} unread in total`}>{data.total_unread} unread</span>
          <button type="button" className="btn btn-sm btn-ghost" onClick={readAll}>Mark all read</button>
        </div>
      )}
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      {ov.loading && <Skeleton variant="row" count={5} />}
      {ov.error && !data && <ErrorState message={`Could not load your conversations: ${ov.error}`} onRetry={ov.reload} />}
      {data && <ChatSetupStatus account={data.account} onRetried={ov.reload} />}
      {data?.engine === "unreachable" && (
        <ErrorState compact message="Chat is not answering right now, so previews and unread counts are missing." onRetry={ov.reload} />
      )}
      {data && (
        <PullToRefresh onRefresh={refresh}>
          <TabPanel base="chats" id={tab}>
            {tab === "all" && (all.length === 0 && data.account.status === "ready"
              ? <EmptyState glyph="talk" title="No conversations yet" text="Start a group, or connect with someone to message them directly."
                  actions={[{ label: "Discover people", href: "/discover" }, { label: "Find a group", href: "/groups/explore" }]} />
              : shown.length === 0 && q.trim() ? noMatch : rows(shown))}
            {tab === "dm" && (<>
              {dms.length > 0 ? rows(dms) : !directExtra && <EmptyState compact glyph="person" title="No direct messages"
                text="Direct messages open with people who accepted your connect request." actions={[{ label: "Discover people", href: "/discover" }]} />}
              {directExtra?.(dms, q.trim())}
            </>)}
            {tab === "group" && (groupsTab ? groupsTab(grps, q.trim())
              : grps.length > 0 ? rows(grps) : <EmptyState compact glyph="group" title="No group chats" actions={[{ label: "Find a group", href: "/groups/explore" }]} />)}
          </TabPanel>
          {data.unread_source === "agora" && data.total_unread > 0 && (
            <p className="inbox-foot">Unread counts show messages since you last opened a conversation from Agora or replied in it.</p>
          )}
        </PullToRefresh>
      )}
    </section>
  );
}
