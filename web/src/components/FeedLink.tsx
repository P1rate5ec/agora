"use client";
import { useState } from "react";
import { FEED_LINK_REASONS, feedLink } from "@/lib/api/account";
import { rememberLinkStart, type FeedLinkResult } from "@/lib/feed/linkReturn";
import { useApi } from "@/lib/useApi";
import { setFeedReconnectAsked, useFeedPaused, useFeedReconnectAsked } from "@/lib/feed/reconnect";
import { Glyph } from "@/components/Glyph";
import { BottomSheet, EmptyState, Skeleton } from "@/components/kit";

/** The connect step's state. `unavailable`: the feed just answered "not linked" (`feed_linked: false`); if the account
 * still counts as connected, the feed refused its stored sign-in, so this becomes a calm "reconnect" step rather than
 * an error. `connect` sends the browser to the address the API returns, then back to the web root, which returns to this screen (lib/feed/linkReturn.ts). */
function useFeedConnect(unavailable: boolean) {
  const status = useApi(() => feedLink.status());
  const asked = useFeedPaused();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const linked = status.data?.linked ?? false;
  // Connected on the account, but the feed says otherwise (or a write was refused): it needs reconnecting.
  const reconnect = linked && (unavailable || asked);
  async function connect() {
    setBusy(true);
    setErr(null);
    try {
      const { authorize_url } = await feedLink.start();
      rememberLinkStart();
      window.location.assign(authorize_url);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not start connecting your feed");
      setBusy(false);
    }
  }
  return { status, linked, reconnect, err, busy, connect };
}

const whyNotLinked = (r: FeedLinkResult) => FEED_LINK_REASONS[r.reason ?? ""] ?? "We could not connect your feed. Please try again.";

/** Home without a feed: the ONE empty state of the screen, inside the feed column, with the connect step as its only
 * action (no card above it saying the same). */
export function FeedLinkEmpty({ result }: { result?: FeedLinkResult | null }) {
  const { status, reconnect, err, busy, connect } = useFeedConnect(true);
  if (status.loading) return <Skeleton variant="post" count={2} label="Checking your feed" />;
  return (
    <EmptyState glyph="voice" headingLevel={2} title={reconnect ? "Reconnect your feed" : "Connect your feed"}
      text={reconnect ? "Its sign-in expired or was turned off, so Agora paused it. Your posts, follows and saved posts are all still there."
        : "This is where you post, and where posts from the researchers you follow show up. Connecting takes one step."}
      actions={[{ label: busy ? "Opening…" : reconnect ? "Reconnect your feed" : "Connect your feed", onClick: () => { if (!busy) void connect(); } }]}>
      {result?.feed === "error" && !err && <p role="alert" className="alert alert-error">{whyNotLinked(result)}</p>}
      {(err ?? status.error) && <p role="alert" className="alert alert-error">{err ?? `Could not check your feed: ${status.error}`}</p>}
    </EmptyState>
  );
}

/** Connects the member's Agora feed (Settings, onboarding, the reconnect sheet): a card with the state in words. */
export function FeedLinkCard({ result, unavailable = false, headingLevel = 2 }: {
  result?: FeedLinkResult | null; unavailable?: boolean; headingLevel?: 2 | 3;
}) {
  const { status, linked, reconnect, err, busy, connect } = useFeedConnect(unavailable);
  const H = headingLevel === 3 ? "h3" : "h2";
  return (
    <section className="card stack" aria-labelledby="feed-link-h">
      <H id="feed-link-h" className="gh"><Glyph k="voice" />{reconnect ? "Reconnect your feed" : "Connect your feed"}</H>
      {reconnect ? (
        <p className="small muted">Your feed&apos;s sign-in expired or was turned off, so Agora paused it for you. Nothing is lost:
          your posts, follows and saved posts are all still there. Reconnect once and everything works again.</p>
      ) : (
        <p className="small muted">Your feed is where you post and follow other researchers. Connecting lets Agora show your feed here and share posts for you when you ask.</p>
      )}
      {result?.feed === "linked" && <p role="status" className="alert">Your feed is connected.</p>}
      {result?.feed === "error" && (
        <p role="alert" className="alert alert-error">{whyNotLinked(result)}</p>
      )}
      {status.error ? <p role="alert" className="alert alert-error">Could not check your feed: {status.error}</p>
        : status.loading ? <Skeleton variant="line" count={1} label="Checking your feed" />
        : <p role="status" className="small">{reconnect ? "Status: needs reconnecting." : linked ? "Status: connected." : "Status: not connected yet."}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {(!linked || reconnect) && !status.loading && (
        <div className="row"><button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void connect()}>
          {busy ? "Opening…" : reconnect ? "Reconnect your feed" : "Connect your feed"}</button></div>
      )}
    </section>
  );
}

/** App-wide: when a feed write (post, reply, like, follow, share) is refused because the feed needs reconnecting,
 * offer the reconnect step in a sheet instead of leaving the member with an error. Mounted once by the shell. */
export function FeedReconnectPrompt() {
  const open = useFeedReconnectAsked();
  return (
    <BottomSheet open={open} onClose={() => setFeedReconnectAsked(false)} title="Your feed needs reconnecting" width={480}
      description="That was not posted. Reconnect your feed, then try again.">
      {open && <FeedLinkCard unavailable headingLevel={3} />}
    </BottomSheet>
  );
}
