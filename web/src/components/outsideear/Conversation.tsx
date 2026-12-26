"use client";
import { useMemo, useState, type FormEvent } from "react";
import { outsideear, type EarConversation } from "@/lib/api/outsideear";
import { account } from "@/lib/api";
import { findIdentifying } from "@/lib/outsideear/identifying";
import { dayOf, errText } from "@/lib/outsideear/words";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { EmptyState } from "@/components/kit";
import { IdentifyingHelper } from "./IdentifyingHelper";
import { EndBox, ReportBox, ThanksBox } from "./ConversationActions";
import { SafetyPanel } from "./SafetyPanel";

export function OutsideEarConversation({ id }: { id: string }) {
  const state = useApi(() => outsideear.conversation(id), [id]);
  return (
    <>
      <PageHeader title={state.data?.counterpart.pen_name ?? "Private conversation"} subtitle={state.data?.topics || undefined} showTitleOnPhone back={{ href: "/outside-ear", label: "Outside Ear" }} />
      {state.error === "not found" ? <EmptyState glyph="ear" title="Nothing here" text="This conversation has ended and was erased, or the link is wrong." actions={[{ label: "Back to Outside Ear", href: "/outside-ear" }]} />
        : <Async state={state}>{(c) => <Thread c={c} onChange={state.reload} />}</Async>}
    </>
  );
}

function Who({ c }: { c: EarConversation }) {
  const o = c.counterpart;
  return (
    <section className="card stack" aria-label="Who you are talking to">
      <p>
        {c.you.role === "requester" ? <><strong>{o.pen_name}</strong> is your adviser.</> : <><strong>{o.pen_name}</strong> asked for your advice.</>}{" "}
        They see you as <strong>{c.you.pen_name}</strong>.
      </p>
      {(o.basis || o.badges.length > 0) && (
        <p className="row">
          {o.basis && <span className={`tag${o.verified ? "" : " tag-accent"}`}>{o.basis}</span>}
          {o.badges.map((b) => <span key={b} className="tag">{b}</span>)}
        </p>
      )}
      <p className="small muted">
        {c.status === "open" ? `Ends ${dayOf(c.ends_on)}. Messages show the day only and take up to 35 minutes to arrive, so neither of you can tell when the other is online.`
          : "This conversation is over."}
        {c.status === "open" && " Blocking someone on Agora does nothing here, so that it cannot reveal who anyone is. To stop, end the conversation below."}
      </p>
    </section>
  );
}

function Thread({ c, onChange }: { c: EarConversation; onChange: () => void }) {
  const closed = c.status !== "open";
  return (
    <div className="oe">
      <SafetyPanel crisis={c.crisis} framing={c.framing} />
      <Who c={c} />
      <section className="card stack" aria-label="Messages">
        <h2>Messages</h2>
        {closed ? <EmptyState compact glyph="shut" title="Closed" text={`The messages are gone from both screens${c.erased_on ? ` and are erased by ${dayOf(c.erased_on)}` : ""}.`} /> : (
          <>
            <ol className="oe-thread">
              <li className={`oe-msg${c.you.role === "requester" ? " mine" : ""}`}>
                <span className="small muted">{c.you.role === "requester" ? "Your question" : "Their question"}</span>
                <p className="oe-text">{c.situation}</p>
              </li>
              {c.messages.map((m) => (
                <li key={m.id} className={`oe-msg${m.author === c.you.pid ? " mine" : ""}`}>
                  <span className="small muted">{m.author === c.you.pid ? "You" : c.counterpart.pen_name} · {dayOf(m.sent_on)}{m.on_its_way && " · on its way"}</span>
                  <p className="oe-text">{m.body}</p>
                </li>
              ))}
            </ol>
            <Composer id={c.id} onSent={onChange} />
          </>
        )}
      </section>
      <ThanksBox c={c} onChange={onChange} />
      <ReportBox c={c} onChange={onChange} />
      {!closed && <EndBox c={c} onChange={onChange} />}
    </div>
  );
}

function Composer({ id, onSent }: { id: string; onSent: () => void }) {
  const me = useApi(() => account.me().catch(() => null), []);
  const [body, setBody] = useState("");
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const known = useMemo(() => [me.data?.display_name ?? ""], [me.data]);
  const flagged = findIdentifying(body, known).length > 0;
  function change(t: string) { setBody(t); setSure(false); }
  async function send(e: FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    if (flagged && !sure) return setSure(true);
    setBusy(true);
    setErr(null);
    try {
      await outsideear.send(id, body.trim());
      change("");
      onSent();
    } catch (x) {
      setErr(errText(x));
      if (errText(x) === "Conversation closed") onSent();
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="stack" onSubmit={send} aria-label="Write a message">
      <div className="field">
        <label htmlFor="oe-body">Message</label>
        <textarea id="oe-body" rows={4} maxLength={4000} value={body} onChange={(e) => change(e.target.value)} autoComplete="off" />
      </div>
      <IdentifyingHelper text={body} known={known} onChange={change} />
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row">
        <button className="btn btn-primary" disabled={busy || !body.trim()}>{busy ? "Sending…" : sure ? "Send it anyway" : "Send"}</button>
        {sure && <span className="small" role="status">This may show who you or others are. Send it as it is?</span>}
        <button type="button" className="btn btn-ghost btn-sm" onClick={onSent}>Check for new messages</button>
      </div>
    </form>
  );
}
