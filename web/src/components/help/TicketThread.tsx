"use client";
import { useState } from "react";
import { timeAgo } from "@/components/ui";
import type { EmailDelivery, Ticket } from "@/lib/api/support";

/** What staff read next to an e-mailed reply. "sent" means the mail server took it, not that it was read. */
export const DELIVERY_LABELS: Record<EmailDelivery, string> = {
  sending: "E-mail on its way", retrying: "E-mail delayed, trying again", failed: "E-mail not delivered", sent: "E-mailed",
};

/** Messages of one ticket plus a reply box. `staff` changes the labels ("Member" vs "You"). */
export function TicketThread({ ticket, staff = false, onReply, onResend }: {
  ticket: Ticket;
  staff?: boolean;
  onReply: (body: string) => Promise<void>;
  /** Staff: try the e-mail of a failed reply again. */
  onResend?: (messageId: string) => Promise<void>;
}) {
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const who = (fromStaff: boolean) => (fromStaff ? (staff ? "Staff" : "Agora support") : (staff ? "Member" : "You"));

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await onReply(body);
      setBody("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <ol className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label="Messages">
        {(ticket.messages ?? []).map((m) => (
          <li key={m.id} className="stack" style={{ gap: 4, borderLeft: `2px solid ${m.from_staff ? "var(--primary)" : "var(--line-2)"}`, paddingLeft: "var(--space-3)" }}>
            <span className="small muted">{who(m.from_staff)}{m.created_at ? ` · ${timeAgo(m.created_at)}` : ""}</span>
            <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{m.body}</p>
            {staff && m.email_delivery && <Delivery state={m.email_delivery} onResend={onResend && (() => onResend(m.id))} />}
          </li>
        ))}
      </ol>
      <form className="stack" onSubmit={send}>
        <div className="field">
          <label htmlFor={`reply-${ticket.id}`}>{staff ? "Reply to member" : "Add a reply"}</label>
          <textarea id={`reply-${ticket.id}`} rows={3} value={body} maxLength={5000} onChange={(e) => setBody(e.target.value)} />
        </div>
        {error && <p role="alert" className="alert alert-error">{error}</p>}
        <div className="row"><button className="btn btn-sm btn-primary" type="submit" disabled={busy || !body.trim()}>Send reply</button></div>
      </form>
    </div>
  );
}

function Delivery({ state, onResend }: { state: EmailDelivery; onResend?: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function again() {
    setBusy(true);
    setError(null);
    try {
      await onResend?.();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : "Could not send it again. Try later.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div className="row">
        <span role="status" className={state === "failed" ? "small alert-error-text" : "small muted"}>{DELIVERY_LABELS[state]}</span>
        {state === "failed" && onResend && (
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void again()}>{busy ? "Sending…" : "Send again"}</button>
        )}
      </div>
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
    </div>
  );
}
