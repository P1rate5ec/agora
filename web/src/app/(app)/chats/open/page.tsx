"use client";
import { Suspense, useCallback, useState, useSyncExternalStore } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { chat, type ChatConversation } from "@/lib/api/chat";
import { conversationKey, placeUrl, safePlace } from "@/lib/chatLinks";
import { config } from "@/lib/config";
import { useApi } from "@/lib/useApi";
import { ChatList, ChatSetupStatus } from "@/components/ChatList";
import { ChatFrame } from "@/components/chat/ChatFrame";
import { ChatPrivacyNote } from "@/components/ChatPrivacyNote";
import { EmptyState, ErrorState, Skeleton, useTopBarBack, useTopBarTitle } from "@/components/kit";
import "@/styles/chats.css";

/** Room for the conversation list next to an open conversation. */
const WIDE = "(min-width: 1180px)";
const query = () => (typeof window.matchMedia === "function" ? window.matchMedia(WIDE) : null);
function useWide(): boolean {
  return useSyncExternalStore((fn) => {
    const mq = query();
    mq?.addEventListener("change", fn);
    return () => mq?.removeEventListener("change", fn);
  }, () => query()?.matches ?? false, () => false);
}

export default function OpenChatPage() {
  return <Suspense fallback={<Skeleton variant="row" count={5} />}><OpenChat /></Suspense>;
}

/** An open conversation inside Agora: /chats/open?at=<place>. The conversation list stays beside it on a wide screen;
 * on a phone it fills the screen under the top bar, and ‹ goes back to Chats. Where chats open in their own tab
 * (config.chatEmbed off) this page only links there. */
function OpenChat() {
  const router = useRouter();
  const at = safePlace(useSearchParams()?.get("at"));
  const wide = useWide();
  const status = useApi(() => chat.status());
  const [listed, setListed] = useState<ChatConversation[]>([]);
  // Without the list beside it, the conversations are still needed for the name in the bar.
  const own = useApi(() => (wide ? Promise.resolve([]) : chat.conversations().then((r) => r.conversations).catch(() => [])), [wide]);
  const me = status.data?.chat_user_id ?? null;
  const key = conversationKey(at, me);
  const conv = key ? (wide ? listed : own.data ?? []).find((c) => conversationKey(c.narrow, me) === key) : undefined;
  const title = conv?.title ?? (key ? "Conversation" : "All chats");
  useTopBarTitle(title);
  useTopBarBack({ href: "/chats", label: "Chats" });

  // The member moved inside the chat: keep the address in step, without a new history entry (the frame made its own).
  const moved = useCallback((place: string) => {
    window.history.replaceState(null, "", `/chats/open?at=${encodeURIComponent(place)}`);
  }, []);
  const open = useCallback((path: string) => router.push(path), [router]);

  const account = status.data?.account;
  const body = !config.chatEmbed ? (
    <EmptyState glyph="talk" title="Chats open in their own tab" text="This conversation is one tap away."
      actions={[{ label: "Open conversation", onClick: () => { window.open(placeUrl(at), "_blank", "noreferrer"); } }, { label: "Back to Chats", href: "/chats" }]} />
  ) : status.error ? <ErrorState message={`Could not open your chats: ${status.error}`} onRetry={status.reload} />
    : !account ? <Skeleton variant="row" count={5} />
      : account.status !== "ready" ? <ChatSetupStatus account={account} onRetried={status.reload} />
        // Without the member's own chat id nobody can tell whose chats this browser has open, so nothing is shown.
        : !me ? <ErrorState message="Could not check your chat account." onRetry={status.reload} />
          : <ChatFrame place={at} title={`Chat: ${title}`} userId={me} onPlace={moved} onOpen={open} />;
  const framed = config.chatEmbed && account?.status === "ready" && !!me;

  return (
    <div className="copen" data-list={(wide && framed) || undefined}>
      {wide && framed && (
        <aside className="copen-list" aria-label="Your conversations">
          <ChatList current={key} me={me} onLoaded={setListed} />
        </aside>
      )}
      <section className="copen-main" aria-label={title}>
        {framed && (
          <nav aria-label="Conversation" className="skip-nav">
            <a href="#chat-frame" className="skip-link" onClick={(e) => {
              e.preventDefault();
              document.getElementById("chat-frame")?.focus();
            }}>Skip to the conversation</a>
          </nav>
        )}
        <header className="copen-head">
          <h1>{title}</h1>
          {conv?.group_id && <Link className="btn btn-sm btn-ghost" href={`/chats/${encodeURIComponent(conv.group_id)}`}>Group details</Link>}
          <ChatPrivacyNote compact />
          <a className="btn btn-sm btn-ghost copen-tab" href={placeUrl(at)} target="_blank" rel="noreferrer">New tab<span className="sr-only">: open this conversation in a new tab</span></a>
        </header>
        {body}
      </section>
    </div>
  );
}
