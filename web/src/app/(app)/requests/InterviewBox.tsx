"use client";
import { useState } from "react";
import { requests } from "@/lib/api";
import type { Interview } from "@/lib/api/requests";
import { dmUrl } from "@/lib/chatLinks";
import { ChatLink } from "@/components/chat/ChatLink";
import { Glyph } from "@/components/Glyph";

/** The Agora call page (/meet/<kind>/<ref>) opens in this tab: the session lives in sessionStorage, which a
 * noopener tab does not get, so a new tab would land on sign-in instead of the call. Other links: a new tab. */
export function callTarget(url: string): { target?: string; rel?: string } {
  return /\/meet\/[^/?#]+\/[^/?#]+$/.test(url) ? {} : { target: "_blank", rel: "noreferrer" };
}

/** Intro chat and call links (no call link on a server without video) plus the one-tap "good fit?" rating that helps matching. */
export function InterviewBox({ iv }: { iv: Interview }) {
  const [rated, setRated] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function rate(goodFit: boolean) {
    setBusy(true);
    setErr(null);
    try {
      await requests.rateInterview(iv.id, goodFit);
      setRated("Thanks, your rating helps matching.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not save rating");
      setBusy(false);
    }
  }
  return (
    <div className="rq-call">
      <strong className="dc-eyebrow"><Glyph k="talk" size="sm" />{iv.jitsi_url ? "Intro call" : "Intro chat"}</strong>
      <div className="rq-call-links">
        {iv.conversation_id && <ChatLink url={dmUrl(iv.conversation_id)} newTab={null}>Open the intro chat</ChatLink>}
        {iv.jitsi_url && <a href={iv.jitsi_url} {...callTarget(iv.jitsi_url)}>Join the video call</a>}
      </div>
      <div className="rq-rate">
        <span className="small">{iv.jitsi_url ? "After the call: good fit?" : "After you talk: good fit?"}</span>
        <button type="button" className="btn btn-sm" onClick={() => rate(true)} disabled={!!rated || busy}>Yes</button>
        <button type="button" className="btn btn-sm" onClick={() => rate(false)} disabled={!!rated || busy}>Not really</button>
      </div>
      {rated && <p role="status" className="small muted" style={{ margin: 0 }}>{rated}</p>}
      {err && <p role="alert" className="rq-err">{err}</p>}
    </div>
  );
}
