"use client";
// Staff: the waitlist. Counts never show an address. The export (confirmed addresses with their consent record and an
// unsubscribe link each) and erasure both need a written reason, which goes into the staff audit trail.
import { useState, type FormEvent } from "react";
import { waitlistAdmin, waitlistCsv, type WaitlistSummary } from "@/lib/api/waitlistAdmin";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { WaitlistSending } from "./WaitlistSending";
import { timeAgo } from "@/components/ui";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { InviteStaff } from "./InviteStaff";

const STEP_UP = "step_up" as const;
const DENIED = "denied" as const;
const MIN_REASON = 10;

function fail(e: unknown, fallback: string): string {
  if (e instanceof ApiError && e.status === 0) return e.message;
  if (e instanceof ApiError && e.status === 403) return "Only admins can do this.";
  if (e instanceof ApiError && e.status === 503) return "Exports are switched off right now.";
  return fallback;
}

export function WaitlistStaff() {
  const q = useApi(async () => {
    try {
      return await waitlistAdmin.summary();
    } catch (e) {
      if (needsStaffStepUp(e)) return STEP_UP;
      if (e instanceof ApiError && e.status === 403) return DENIED;
      throw e;
    }
  });
  if (q.error) return <ErrorState message="Could not load the waitlist." onRetry={q.reload} />;
  if (q.loading || q.data === undefined) return <Skeleton variant="card" count={2} label="Loading the waitlist" />;
  if (q.data === STEP_UP) return <StaffStepUp />;
  if (q.data === DENIED) return <EmptyState glyph="private" title="Admins only" text="The waitlist is managed by Agora admins." />;
  return (
    <div className="stack">
      <Summary s={q.data} onReload={q.reload} />
      {q.data.sending.limits && <WaitlistSending s={q.data.sending.limits} onDone={q.reload} />}
      <InviteStaff />
      <ExportForm disabled={q.data.confirmed === 0} />
      <EraseForm onDone={q.reload} />
    </div>
  );
}

function Summary({ s, onReload }: { s: WaitlistSummary; onReload: () => void }) {
  const fields = Object.entries(s.confirmed_by_field).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const removed = Object.entries(s.removed).filter(([, n]) => n > 0);
  return (
    <section className="card stack" aria-labelledby="wl-sum-h">
      <div className="spread">
        <h2 id="wl-sum-h" className="gh">Sign-ups</h2>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onReload}>Refresh</button>
      </div>
      <p className="row" style={{ margin: 0 }}>
        <span className={s.open ? "tag tag-accent" : "tag"}>{s.open ? "Open" : "Closed"}</span>
        {s.email === "fake" && <span className="tag">E-mail is not being sent (test sender)</span>}
      </p>
      {!s.open && s.open_setting && s.problems.length > 0 && (
        <div role="alert" className="alert alert-error">
          <p className="flush">The waitlist is switched on but stays closed until this is fixed:</p>
          <ul>{s.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      <ul className="plain" aria-label="Totals">
        <li className="spread"><span>Confirmed</span><strong>{s.confirmed}</strong></li>
        <li className="spread"><span>Waiting for confirmation</span><strong>{s.pending}</strong></li>
        <li className="spread"><span>Join requests received</span><strong>{s.join_requests}</strong></li>
      </ul>
      {fields.length > 0 && (
        <>
          <h3 className="st-sub">Confirmed, by field</h3>
          <ul className="plain" aria-label="Confirmed by field">
            {fields.map(([k, n]) => <li key={k} className="spread small"><span>{k.replace(/_/g, " ")}</span><strong>{n}</strong></li>)}
          </ul>
        </>
      )}
      {removed.length > 0 && (
        <p className="small muted flush">Removed so far: {removed.map(([k, n]) => `${n} ${k.replace(/_/g, " ")}`).join(", ")}.</p>
      )}
      {(s.sending.deferred_total > 0 || s.sending.in_flight > 0 || s.sending.last_failure_at) && (
        <p className="small flush" role="status">
          Confirmation e-mails: {s.sending.in_flight} being sent, {s.sending.deferred_total} delayed so far
          {s.sending.last_failure_at ? `, last problem ${timeAgo(s.sending.last_failure_at)}` : ""}
          {s.sending.next_attempt_at ? `, next try ${timeAgo(s.sending.next_attempt_at)}` : ""}.
        </p>
      )}
    </section>
  );
}

function Reason({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  return (
    <div className="field">
      <label htmlFor={id}>Reason (kept in the staff log)</label>
      <input id={id} value={value} onChange={(e) => onChange(e.target.value)} maxLength={500} autoComplete="off" aria-describedby={`${id}-h`} />
      <p id={`${id}-h`} className="small muted flush">At least {MIN_REASON} characters: say why, for example the mailing or the request it is for.</p>
    </div>
  );
}

function ExportForm({ disabled }: { disabled: boolean }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (reason.trim().length < MIN_REASON) {
      setErr(`Write a reason of at least ${MIN_REASON} characters.`);
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      const rows = await waitlistAdmin.exportConfirmed(reason.trim());
      const url = URL.createObjectURL(new Blob([waitlistCsv(rows)], { type: "text/csv;charset=utf-8" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `agora-waitlist-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
      setMsg(`${rows.length} confirmed ${rows.length === 1 ? "address" : "addresses"} downloaded. Keep the file private and delete it when the mailing is done.`);
      setReason("");
    } catch (e2) {
      if (needsStaffStepUp(e2)) setStepUp(true);
      else setErr(fail(e2, "Could not export. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" aria-labelledby="wl-exp-h" onSubmit={(e) => void submit(e)}>
      <h2 id="wl-exp-h" className="gh">Export confirmed addresses</h2>
      <p className="small muted flush">A CSV with each address, its field, the consent text it agreed to and when, and its own unsubscribe link. Every mailing must carry that link.</p>
      <Reason id="wl-exp-reason" value={reason} onChange={setReason} />
      {stepUp && <StaffStepUp />}
      {msg && <p role="status" className="alert flush">{msg}</p>}
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
      <div className="row"><button type="submit" className="btn btn-sm" disabled={busy || disabled}>{busy ? "Preparing…" : "Download CSV"}</button>
        {disabled && <span className="small muted">Nobody has confirmed yet.</span>}</div>
    </form>
  );
}

function EraseForm({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setErr("Enter the e-mail address to erase.");
      return;
    }
    if (reason.trim().length < MIN_REASON) {
      setErr(`Write a reason of at least ${MIN_REASON} characters.`);
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      const out = await waitlistAdmin.erase(email.trim(), reason.trim());
      setMsg(out.removed ? "The address was erased from the waitlist." : "That address is not on the waitlist. Nothing was changed.");
      setEmail("");
      setReason("");
      if (out.removed) onDone();
    } catch (e2) {
      if (needsStaffStepUp(e2)) setStepUp(true);
      else setErr(fail(e2, "Could not erase the address. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" aria-labelledby="wl-erase-h" onSubmit={(e) => void submit(e)}>
      <h2 id="wl-erase-h" className="gh">Erase an address on request</h2>
      <p className="small muted flush">For someone who asks to be removed and no longer has their unsubscribe link.</p>
      <div className="field">
        <label htmlFor="wl-erase-email">E-mail address</label>
        <input id="wl-erase-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={320} autoComplete="off" />
      </div>
      <Reason id="wl-erase-reason" value={reason} onChange={setReason} />
      {stepUp && <StaffStepUp />}
      {msg && <p role="status" className="alert flush">{msg}</p>}
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
      <div className="row"><button type="submit" className="btn btn-sm btn-danger" disabled={busy}>{busy ? "Erasing…" : "Erase address"}</button></div>
    </form>
  );
}
