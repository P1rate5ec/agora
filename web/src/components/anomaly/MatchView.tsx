"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { anomaly, type AnomalyMatch } from "@/lib/api/anomaly";
import { REPORT_REASONS, type ReportReason } from "@/lib/api/moderation";
import { REASON_LABELS } from "@/lib/api/safety";
import { invalidate } from "@/lib/queryCache";
import { useQuery } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, PageHeader } from "@/components/ui";
import { Select } from "@/components/kit";
import { day, errText, needsMe, penName, SAME_LABELS } from "./words";
import { matchesKey } from "./Drawer";

export function MatchView({ id }: { id: string }) {
  const state = useQuery(["anomaly", "match", id], () => anomaly.match(id));
  return (
    <>
      <PageHeader title="A similar result" topBarTitle="Match" back={{ href: "/anomaly-drawer?tab=matches", label: "Matches" }} />
      <Async state={state}>
        {(m) => <Match m={m} onChange={(next) => { state.setData(next); invalidate(matchesKey); }} />}
      </Async>
    </>
  );
}

function Match({ m, onChange }: { m: AnomalyMatch; onChange: (m: AnomalyMatch) => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<AnomalyMatch>) => {
    setErr(null);
    setBusy(true);
    try {
      onChange(await fn());
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  const open = m.status === "introduced" || m.status === "connected";
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="an-same">
        <h2 id="an-same">What the two results have in common</h2>
        <ul className="an-same">{m.same.map((s) => <li key={s}>{SAME_LABELS[s]}</li>)}</ul>
        <p className="small muted">
          Compared with your entry {m.my_entry_label ? <Link href={`/anomaly-drawer/${encodeURIComponent(m.my_entry_id)}`}>{m.my_entry_label}</Link> : "(deleted)"}.
          A computer compared them, so this can be a coincidence. Neither of you sees the other&apos;s entry.
        </p>
      </section>
      <section className="card stack" aria-live="polite" aria-busy={busy} aria-labelledby="an-step">
        <Step m={m} busy={busy} run={run} />
        {err && <p role="alert" className="alert alert-error">{err}</p>}
      </section>
      {open && <Leave m={m} run={run} />}
    </div>
  );
}

function Step({ m, busy, run }: { m: AnomalyMatch; busy: boolean; run: (fn: () => Promise<AnomalyMatch>) => void }) {
  const consent = (yes: boolean) => () => run(() => anomaly.consent(m.match_id, yes));
  const share = (yes: boolean) => () => run(() => anomaly.shareName(m.match_id, yes));
  const until = m.ends_on ? day(m.ends_on) : "";
  const head = (t: string) => <h2 id="an-step">{t}</h2>;

  if (needsMe(m) || m.status === "declined") {
    const no = m.status === "declined";
    return (
      <>
        {head(no ? "You said no" : "Do you want to be introduced?")}
        <p>{no ? `The other person is not told. You can still change your mind until ${until}.`
          : "If you both say yes, you see each other's pen name. No real names yet, and nothing from your entry. If you say no, they are not told."}</p>
        <div className="row">
          <button type="button" className={`btn${no ? "" : " btn-primary"}`} disabled={busy} onClick={consent(true)}>{no ? "Yes, introduce us after all" : "Yes, introduce us"}</button>
          {!no && <button type="button" className="btn" disabled={busy} onClick={consent(false)}>No thanks</button>}
        </div>
        {!no && <p className="small muted">You can answer until {until}.</p>}
      </>
    );
  }
  if (m.status === "pending") {
    return (
      <>
        {head("You said yes")}
        <p>We ask the other person too, and tell you if they say yes. If you hear nothing by {until}, it did not work out. We do not say why.</p>
        <div><button type="button" className="btn" disabled={busy} onClick={consent(false)}>Take back my yes</button></div>
      </>
    );
  }
  if (m.status === "introduced") {
    const logged = m.introduction?.their_logged_on;
    return (
      <>
        {head(`Meet ${penName(m)}`)}
        <p>You both said yes.{logged ? ` They logged their result on ${day(logged)}.` : ""}</p>
        {m.my_name_shared ? (
          <>
            <p>You offered to share your name. Once they do too, you see each other&apos;s name and a connect request is sent for you.</p>
            <div><button type="button" className="btn" disabled={busy} onClick={share(false)}>Take back my offer</button></div>
          </>
        ) : (
          <>
            <p>To talk, you both share your real name. Your name is shown only if they share theirs too, and then a connect request is sent for you.</p>
            <div><button type="button" className="btn btn-primary" disabled={busy} onClick={share(true)}>Share my name</button></div>
          </>
        )}
        <p className="small muted">Open until {until}.</p>
      </>
    );
  }
  if (m.status === "connected" && m.person) {
    const p = m.person;
    return (
      <>
        {head(`This is ${p.display_name}`)}
        <p>{{ connected: "You are connected. You can message each other.", pending: "A connect request is on its way between you.",
          none: "You both shared your name. Send a connect request from their profile to talk." }[p.request]}</p>
        <div className="row">
          <Link href={`/profile/${encodeURIComponent(p.user_id)}`} className="btn btn-primary">Open their profile</Link>
          {p.request === "pending" && <Link href="/requests" className="btn">See requests</Link>}
        </div>
      </>
    );
  }
  return (
    <>
      {head("This match has ended")}
      <p>Your entry stays in the drawer. We keep comparing it if you left that on.</p>
    </>
  );
}

function Leave({ m, run }: { m: AnomalyMatch; run: (fn: () => Promise<AnomalyMatch>) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ReportReason>(REPORT_REASONS[0]);
  const [details, setDetails] = useState("");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  async function send(e: FormEvent) {
    e.preventDefault();
    try {
      await anomaly.report(m.match_id, reason, details);
      setOpen(false);
      setNote({ ok: true, text: "Thanks. Our moderators will review this report." });
    } catch (ex) {
      setNote({ ok: false, text: errText(ex, "The report was not sent. Please try again.") });
    }
  }
  return (
    <div className="stack">
      <div className="row">
        <ConfirmButton label="End this match" question="End this match? Neither of you can open the other's details here after that." yesLabel="End it"
          onConfirm={() => run(() => anomaly.end(m.match_id))} />
        <button type="button" className="btn btn-sm btn-ghost" aria-expanded={open} onClick={() => setOpen(!open)}>Report</button>
      </div>
      {open && (
        <form className="card stack" onSubmit={send} aria-label="Report this person">
          <div className="field">
            <label htmlFor="an-reason">Reason</label>
            <Select id="an-reason" value={reason} onChange={(v) => setReason(v as ReportReason)} options={REPORT_REASONS.map((r) => ({ value: r, label: REASON_LABELS[r] ?? r }))} />
          </div>
          <div className="field">
            <label htmlFor="an-details">Details (optional)</label>
            <textarea id="an-details" value={details} maxLength={500} onChange={(e) => setDetails(e.target.value)} />
          </div>
          <div><button type="submit" className="btn btn-primary">Send report</button></div>
        </form>
      )}
      {note && <p role={note.ok ? "status" : "alert"} className={note.ok ? "small" : "alert alert-error"}>{note.text}</p>}
    </div>
  );
}
