"use client";
import Link from "next/link";
import { useState } from "react";
import { outsideear, type EarConversationRow, type EarRequest } from "@/lib/api/outsideear";
import { dayOf, errText, REQUEST_STATUS } from "@/lib/outsideear/words";
import { ConfirmButton } from "@/components/Confirm";
import { StatusTag } from "@/components/ui";
import { YourTurn } from "@/components/kit";

/** The member's own questions, with what happens to each and what they can do. */
export function MyQuestions({ items, onChange }: { items: EarRequest[]; onChange: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>) {
    setErr(null);
    try { await fn(); } catch (x) { setErr(errText(x)); }
    onChange();
  }
  return (
    <section className="card stack" aria-label="My questions">
      <h2>My questions</h2>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <ul className="oe-items">
        {items.map((r) => {
          const s = REQUEST_STATUS[r.status] ?? REQUEST_STATUS.closed;
          return (
            <li key={r.id} className="oe-item">
              <div className="spread"><strong>{r.topics}</strong><StatusTag status={r.status} label={s.label} /></div>
              <p className="small">{s.text}{r.status === "matching" && r.search_until && ` We keep looking until ${dayOf(r.search_until)}. If this cannot wait, please do not wait for us.`}</p>
              <details><summary className="small">What you wrote on {dayOf(r.asked_on)}</summary><p className="oe-text small">{r.situation}</p></details>
              <div className="row">
                {r.status === "matched" && r.conversation_id && <Link className="btn btn-sm btn-primary" href={`/outside-ear/${encodeURIComponent(r.conversation_id)}`}>Open the conversation</Link>}
                {r.can_ask_again && <ConfirmButton label="Ask new advisers" danger={false} yesLabel="Ask again" onConfirm={() => run(() => outsideear.askAgain(r.id))}
                  question="Send the same question to advisers who have not seen it? The people you keep out stay the same." />}
                {(r.status === "matching" || r.status === "matched") && <ConfirmButton label={r.status === "matched" ? "End it" : "Withdraw"} yesLabel={r.status === "matched" ? "End it" : "Withdraw"} onConfirm={() => run(() => outsideear.closeRequest(r.id))}
                  question={r.status === "matched" ? "End the conversation? The messages disappear for both of you and are erased within a week." : "Withdraw this question? Advisers no longer see it."} />}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function ConversationList({ items }: { items: EarConversationRow[] }) {
  return (
    <section className="card stack" aria-label="Conversations">
      <h2>Conversations</h2>
      <ul className="oe-items">
        {items.map((c) => (
          <li key={c.id} className="oe-item">
            <div className="spread">
              <span><Link href={`/outside-ear/${encodeURIComponent(c.id)}`}><strong>{c.pen_name}</strong></Link>{" "}
                <span className="small muted">{c.role === "requester" ? "advises you" : "asked you"}</span></span>
              <span className="row">{c.unread && <YourTurn>New message</YourTurn>}<StatusTag status={c.status} label={c.status === "open" ? "Open" : "Closed"} /></span>
            </div>
            <p className="small muted">{[c.topics, c.status === "open" ? `ends ${dayOf(c.ends_on)}` : ""].filter(Boolean).join(" · ")}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
