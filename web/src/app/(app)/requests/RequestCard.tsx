"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import type { ConnectRequest } from "@/lib/api/requests";
import { chatsHref } from "@/lib/chatLinks";
import { StatusTag, timeAgo } from "@/components/ui";
import { Avatar, pop } from "@/components/kit";
import { InterviewBox } from "./InterviewBox";
import { ReportContent } from "@/components/ReportContent";

const LONG_NOTE = 180;

/** One connect request. Incoming pending: Accept / Decline. Sent pending: Withdraw. Accepted: a quiet celebration,
 * "Message" into the new chat and the intro call. A refused action shows why, inside the card, next to its button. */
export function RequestCard({ r, box, onAccept, onDecline, onWithdraw }: {
  r: ConnectRequest; box: "incoming" | "outgoing";
  onAccept: (r: ConnectRequest) => Promise<void>; onDecline: (r: ConnectRequest) => void; onWithdraw: (r: ConnectRequest) => void;
}) {
  const other = box === "incoming" ? r.from_user : r.to_user;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const card = useRef<HTMLElement>(null);
  const wasPending = useRef(r.status === "pending");
  useEffect(() => {
    if (r.status === "accepted" && wasPending.current) pop(card.current);
    wasPending.current = r.status === "pending";
  }, [r.status]);

  async function accept() {
    setErr(null);
    setBusy(true);
    try {
      await onAccept(r);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not accept the request. Try again.");
    } finally {
      setBusy(false);
    }
  }
  const long = r.note.length > LONG_NOTE || r.note.split("\n").length > 3;
  const accepted = r.status === "accepted";

  return (
    <article ref={card} className={`rq-card${accepted ? " is-accepted" : ""}`} aria-labelledby={`rq-${r.id}`}>
      <div className="rq-head">
        <Avatar name={other.display_name} userId={other.user_id} size="md" ring={accepted} />
        <div className="rq-who">
          <Link id={`rq-${r.id}`} href={`/profile/${encodeURIComponent(other.user_id)}`}>{other.display_name}</Link>
          <span className="rq-time"><time dateTime={r.created_at}>{timeAgo(r.created_at)}</time></span>
        </div>
        {r.status !== "pending" && <StatusTag status={r.status} />}
      </div>
      {r.note && (
        <>
          <p className={`rq-note${long && !open ? " is-clamped" : ""}`}>{r.note}</p>
          <ReportContent surface="requests:request" id={r.id} what="this note" />
          {long && (
            <button type="button" className="dc-quiet" style={{ alignSelf: "flex-start" }} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
              {open ? "Show less" : "Read the whole note"}
            </button>
          )}
        </>
      )}
      {r.proposed_time && (
        <p className="small muted flush">Suggested time: <time dateTime={r.proposed_time}>
          {new Date(r.proposed_time).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</time></p>
      )}
      {r.status === "pending" ? (
        <>
          <div className="rq-acts">
            {box === "incoming" ? (
              <>
                <button type="button" className="btn btn-primary" onClick={accept} disabled={busy} aria-busy={busy}>
                  {busy ? "Accepting…" : "Accept"}
                </button>
                <button type="button" className="btn" onClick={() => onDecline(r)} disabled={busy}>Decline</button>
              </>
            ) : (
              <button type="button" className="btn" onClick={() => onWithdraw(r)}>Withdraw</button>
            )}
          </div>
          {err && <p role="alert" className="rq-err">{err}</p>}
        </>
      ) : (
        <div className="rq-done">
          <p className="small muted" role="status">
            {accepted ? "You are connected. A private chat with starter questions is open in Chats." : `This request was ${r.status}.`}
          </p>
          {accepted && (
            <Link href={chatsHref(r.interview?.conversation_id)} className="btn btn-primary btn-sm rq-hello">Message</Link>
          )}
          {r.interview && <InterviewBox iv={r.interview} />}
        </div>
      )}
    </article>
  );
}
