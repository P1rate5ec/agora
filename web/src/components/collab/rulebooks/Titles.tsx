"use client";
import { useState, type FormEvent } from "react";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { ConfirmButton } from "@/components/Confirm";
import { ReportContent } from "@/components/ReportContent";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { rulebooks, type RuledTitle } from "./api";
import { percent } from "./words";
import { message } from "./parts";

const STATUS = { asserted: "Waiting for signatures", confirmed: "Signed by everyone listed", disputed: "In dispute" };

/** The titles a rulebook set the shares of, with objecting and taking an objection back. */
export function Titles({ groupId }: { groupId: string }) {
  const [offset, setOffset] = useState(0);
  const list = useApi(() => rulebooks.titles(groupId, offset), [groupId, offset]);
  const d = list.data;
  return (
    <section className="card stack" aria-labelledby="rb-titles">
      <h2 id="rb-titles">Titles set by your rulebook</h2>
      {list.error ? <ErrorState message={list.error} onRetry={list.reload} compact />
        : !d ? <Skeleton variant="row" count={2} label="Loading titles" />
        : !d.available ? <p className="notice">The title register is not switched on, so there is nothing to list.</p>
        : d.items.length === 0 ? <EmptyState compact title="No titles yet" text="When your group registers something in the title register, its default shares show here." />
        : <ul style={{ listStyle: "none", padding: 0, margin: 0 }} className="stack">{d.items.map((t) => <Title key={t.id} t={t} onChange={list.reload} />)}</ul>}
      {d && d.total > d.page_size && (
        <div className="row">
          <button className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - d.page_size))}>Newer</button>
          <button className="btn btn-sm" disabled={offset + d.page_size >= d.total} onClick={() => setOffset(offset + d.page_size)}>Older</button>
        </div>
      )}
    </section>
  );
}

function Title({ t, onChange }: { t: RuledTitle; onChange: () => void }) {
  const [writing, setWriting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  async function object(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const r = await rulebooks.object(t.id, reason);
      setDone(r.dispute_opened ? "Objection recorded and a dispute opened." : "Objection recorded. Your group admins are told.");
      setWriting(false); setReason("");
      onChange();
    } catch (x) { setErr(message(x)); } finally { setBusy(false); }
  }
  return (
    <li className="stack">
      <div className="spread"><h3 style={{ margin: 0 }}>{t.title}</h3><span className="tag">{STATUS[t.status]}</span></div>
      <p className="small muted">Registered by {t.created_by_name}{t.version ? ` under version ${t.version}` : ""}.</p>
      <ul aria-label={`Shares of ${t.title}`} style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {t.owners.map((o) => <li key={o.user_id ?? o.name} className="spread"><span>{o.name}</span><strong>{percent(o.share_bps)}</strong></li>)}
      </ul>
      {t.awaiting_cosign.length > 0 && <p className="small">Still to sign in the title register: {t.awaiting_cosign.join(", ")}.</p>}
      {t.objection_until && <p className="small">{t.window_open ? `Objections open until ${formatAbsolute(t.objection_until)}.` : "The time to object has passed. You can still open a dispute in Governance."}</p>}
      {t.objections.length > 0 && (
        <ul aria-label={`Objections to ${t.title}`}>
          {t.objections.map((o) => <li key={o.id}>{o.mine ? "You" : o.name}: {o.reason}{o.withdrawn ? " (withdrawn)" : ""} <ReportContent surface="rulebooks:objection" id={o.id} what="this objection" mine={o.mine} /></li>)}
        </ul>
      )}
      {t.my_objection ? (
        <div><ConfirmButton label="Withdraw my objection" question="Withdraw it? A dispute already opened stays in Governance." yesLabel="Withdraw"
          onConfirm={() => rulebooks.withdrawObjection(t.id).then(onChange, (e) => setErr(message(e)))} /></div>
      ) : t.window_open && !writing ? (
        <div><button className="btn btn-sm" onClick={() => setWriting(true)}>Object to these shares</button></div>
      ) : t.window_open && (
        <form className="stack" onSubmit={object} aria-label={`Object to ${t.title}`}>
          <div className="field"><label htmlFor={`rb-why-${t.id}`}>Why these shares are wrong</label>
            <textarea id={`rb-why-${t.id}`} value={reason} onChange={(e) => setReason(e.target.value)} required maxLength={3900} rows={3} autoFocus /></div>
          <p className="small muted">Your group sees your name and reason. The first objection opens a dispute.</p>
          <div className="row">
            <button className="btn btn-sm btn-primary" disabled={busy || !reason.trim()}>{busy ? "Sending…" : "Send objection"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setWriting(false)}>Cancel</button>
          </div>
        </form>
      )}
      {done && <p role="status" className="small">{done}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </li>
  );
}
