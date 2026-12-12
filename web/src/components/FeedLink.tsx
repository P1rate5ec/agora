"use client";
import { useState } from "react";
import { FEED_LINK_REASONS, feedLink } from "@/lib/api/account";
import { useApi } from "@/lib/useApi";
import { setFeedReconnectAsked, useFeedPaused, useFeedReconnectAsked } from "@/lib/feed/reconnect";
import { Glyph } from "@/components/Glyph";
import { BottomSheet, Skeleton } from "@/components/kit";

/** Connects the member's Agora feed. The page sends the browser to the address the API returns, then back to the web
 * root. `unavailable`: the feed just answered "not linked" (`feed_linked: false`); if the account still counts as
 * connected, the feed refused its stored sign-in, so this becomes a calm "reconnect" step rather than an error. */
export function FeedLinkCard({ result, unavailable = false, headingLevel = 2 }: {
  result?: { feed: string; reason?: string } | null; unavailable?: boolean; headingLevel?: 2 | 3;
}) {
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
      window.location.assign(authorize_url);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not start connecting your feed");
      setBusy(false);
    }
  }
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
        <p role="alert" className="alert alert-error">{FEED_LINK_REASONS[result.reason ?? ""] ?? "We could not connect your feed. Please try again."}</p>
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
