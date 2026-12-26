"use client";
import { useState } from "react";
import { requests } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { dmUrl } from "@/lib/chatLinks";
import { askAgainMessage } from "@/lib/askAgain";
import { ConnectSheet } from "../ConnectSheet";
import { BottomSheet, IconButton, MoreIcon, toast } from "../kit";
import { BlockReport } from "../BlockReport";
import { Glyph } from "../Glyph";
import { ChatLink } from "../chat/ChatLink";
import { FollowButton } from "./FollowButton";
import { RemoveConnection } from "./RemoveConnection";

/** Someone else's profile: a "Connected" status chip (M20), then Message or Connect as the wide primary button,
 * Follow, and More. Connect opens the note form. Block, Mute, Restrict and Report sit
 * behind "More" in a sheet, every one of them still a tap away. Connect is optimistic: it flips to "Request sent" at
 * once and rolls back, saying why, if the server refuses. */
export function ProfileActions({ userId, name }: { userId: string; name: string }) {
  const conns = useQuery(["requests", "connections"], () => requests.connections());
  const outgoing = useQuery(["requests", "outgoing"], () => requests.list("outgoing"));
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [wait, setWait] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);
  const [more, setMore] = useState(false);
  const conn = conns.data?.find((c) => c.user_id === userId);
  const pending = sent || !!outgoing.data?.some((r) => r.to_user.user_id === userId && r.status === "pending");

  async function connect(note: string, proposedTime?: string) {
    setComposing(false);
    setErr(null);
    setWait(null);
    setSent(true);
    setBusy(true);
    try {
      await requests.send(userId, note, proposedTime);
      invalidate(["requests"]);
      toast({ message: `Request sent to ${name}.`, tone: "success" });
    } catch (e) {
      setSent(false);
      const later = askAgainMessage(e, name);
      if (later) setWait(later);
      else setErr(e instanceof Error ? e.message : "Could not send the request. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {conn && <p className="pv-chip" aria-live="polite"><Glyph k="bond" size="sm" />Connected</p>}
      <div className="pv-btns">
        {conn ? (
          conn.conversation_id
            ? <ChatLink className="btn btn-primary pv-main" url={dmUrl(conn.conversation_id)} newTab={null}>Message</ChatLink>
            : null
        ) : (
          <button type="button" className="btn btn-primary pv-main" disabled={pending || busy} aria-haspopup="dialog" onClick={() => setComposing(true)}>
            {pending ? "Request sent" : "Connect"}
          </button>
        )}
        <FollowButton userId={userId} name={name} />
        <IconButton label={`More for ${name}`} icon={MoreIcon} variant="outline"
          aria-haspopup="dialog" aria-expanded={more} onClick={() => setMore(true)} />
      </div>
      {err && <p role="alert" className="small alert alert-error pv-err">{err}</p>}
      {wait && <p role="status" className="small muted pv-err">{wait}</p>}
      <ConnectSheet open={composing} name={name} userId={userId} onClose={() => setComposing(false)}
        onSend={(note, when) => void connect(note, when)} />
      <BottomSheet open={more} onClose={() => setMore(false)} title={name} width={480}
        description="Block, mute and restrict are private: they are not told. Reports go to Agora's moderators.">
        <BlockReport targetId={userId} userId={userId} name={name} layout="sheet" />
        {conn && <RemoveConnection userId={userId} name={name} onDone={() => setMore(false)} />}
      </BottomSheet>
    </>
  );
}
