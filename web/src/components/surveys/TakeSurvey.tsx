"use client";
import Link from "next/link";
import { formatDay } from "@/lib/format";
import { useState, type FormEvent } from "react";
import { Discussion } from "./Discussion";
import { surveys, type AnswerValue, type PublicSurvey, type Question } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { AskButton, ConfirmButton } from "@/components/Confirm";

function Input({ q, value, onChange }: { q: Question; value: AnswerValue | undefined; onChange: (v: AnswerValue | undefined) => void }) {
  const id = `ans-${q.id}`;
  if (q.type === "single" || q.type === "attention") {
    return (
      <div role="radiogroup" aria-labelledby={`${id}-l`} className="stack">
        {q.options!.map((o) => (
          <label key={o} className="check"><input type="radio" name={id} checked={value === o} onChange={() => onChange(o)} /> {o}</label>
        ))}
      </div>
    );
  }
  if (q.type === "multi") {
    const cur = Array.isArray(value) ? value : [];
    return (
      <div role="group" aria-labelledby={`${id}-l`} className="stack">
        {q.options!.map((o) => (
          <label key={o} className="check"><input type="checkbox" checked={cur.includes(o)} onChange={(e) => onChange(e.target.checked ? [...cur, o] : cur.filter((x) => x !== o))} /> {o}</label>
        ))}
      </div>
    );
  }
  if (q.type === "scale") {
    const steps = Array.from({ length: (q.max ?? 5) - (q.min ?? 1) + 1 }, (_, i) => (q.min ?? 1) + i);
    return (
      <div role="radiogroup" aria-labelledby={`${id}-l`} className="row">
        {q.labels?.[0] && <span className="small muted">{q.labels[0]}</span>}
        {steps.map((s) => <label key={s} className="check"><input type="radio" name={id} checked={value === s} onChange={() => onChange(s)} /> {s}</label>)}
        {q.labels?.[1] && <span className="small muted">{q.labels[1]}</span>}
      </div>
    );
  }
  if (q.type === "number") {
    return <input id={id} aria-labelledby={`${id}-l`} type="number" min={q.min ?? undefined} max={q.max ?? undefined} step="any"
      value={typeof value === "number" ? value : ""} onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))} />;
  }
  return <textarea id={id} aria-labelledby={`${id}-l`} maxLength={2000} rows={3} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value)} />;
}

/** What "anonymous" covers and what it does not, in the member's words. Nothing here may promise more than the server does. */
function WhatAnonymousMeans({ survey }: { survey: PublicSurvey }) {
  const poll = survey.audience === "group";
  return (
    <details>
      <summary className="small">What anonymous means here</summary>
      <ul className="small stack" style={{ marginTop: "var(--space-2)" }}>
        <li>The team never sees who answered, or when.</li>
        <li>{poll ? "Totals show only after the poll closes, and only if at least 5 people answered." : `Totals show ${survey.min_k} or more people at a time. Counts of one or two people are not shown.`}</li>
        {survey.questions.some((q) => q.type === "text") && <li>Written answers are shown word for word. Someone who knows you may recognise your style or a detail.</li>}
        {survey.raw_export && <li>In the downloaded rows, all your answers stand together in one row. An unusual combination could point to you.</li>}
        <li>{poll ? "In a small group, people who tell each other what they chose can work out something about the rest." : "People who work together and tell each other their answers can work out something about the rest."}</li>
        <li>If you comment, your pen name and the time are shown.</li>
        <li>Agora&rsquo;s database holds a scrambled code instead of your name, so that you can withdraw. Only Agora&rsquo;s own server key can link it to you; the team can never get it.</li>
      </ul>
    </details>
  );
}

/** For someone who already answered: they can still withdraw while it is open, and join the discussion. */
export function AlreadyAnswered({ id }: { id: string }) {
  const [state, setState] = useState<"answered" | "withdrawn">("answered");
  const [err, setErr] = useState<string | null>(null);
  const mine = useApi(() => surveys.answered(), [id]);
  const over = mine.data?.find((x) => x.id === id)?.can_withdraw === false;
  return (
    <div className="stack">
      <section className="card stack" aria-label="Already answered">
        <h2>{state === "withdrawn" ? "Your answers were withdrawn and deleted." : "You already answered this survey."}</h2>
        {state === "answered" && (
          <>
            <p className="small muted">Your answers are stored without your name, so they cannot be shown back to you. {over ? "The survey has closed, so they can no longer be withdrawn." : "While the survey is open you can withdraw them, then answer again."}</p>
            {!over && <div><ConfirmButton label="Withdraw my answers" question="Delete the answers you sent?" yesLabel="Withdraw"
              onConfirm={async () => { try { await surveys.withdraw(id); setState("withdrawn"); setErr(null); } catch (x) { setErr(x instanceof Error ? x.message : "Could not withdraw"); } }} /></div>}
          </>
        )}
        {err && <p role="alert" className="alert alert-error">{err}</p>}
      </section>
      <Discussion id={id} />
    </div>
  );
}

/** Answer one survey. Opening this page starts the server's anti-bot timer (GET /take). */
export function TakeSurvey({ survey }: { survey: PublicSurvey }) {
  const [vals, setVals] = useState<Record<string, AnswerValue | undefined>>({});
  const [consent, setConsent] = useState(false);
  const [done, setDone] = useState<{ until: string | null } | null>(null);
  const [withdrawn, setWithdrawn] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reported, setReported] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const answers: Record<string, AnswerValue> = {};
    for (const [k, v] of Object.entries(vals)) if (v !== undefined && v !== "" && !(Array.isArray(v) && !v.length)) answers[k] = v;
    const missing = survey.questions.filter((q) => q.required && !(q.id in answers));
    if (missing.length) { setErr(`Please answer: ${missing.map((q) => q.text).join("; ")}`); return; }
    setBusy(true);
    setErr(null);
    try {
      const r = await surveys.answer(survey.id, consent, answers);
      setDone({ until: r.can_withdraw_until });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not send your answers");
    } finally {
      setBusy(false);
    }
  }

  if (withdrawn) {
    return (
      <section className="card stack" aria-label="Withdrawn">
        <h2>Your answers were withdrawn and deleted.</h2>
        <div><Link className="btn btn-sm" href="/surveys">Back to surveys</Link></div>
      </section>
    );
  }
  if (done) {
    return (
      <div className="stack">
        <section className="card stack" aria-label="Thank you">
          <h2>Thank you. Your answers were recorded anonymously.</h2>
          <p className="small muted">{done.until ? `You can withdraw them until ${formatDay(done.until)}.` : "You can withdraw them while the survey is open."}</p>
          <div className="row"><Link className="btn btn-sm btn-primary" href="/surveys">Back to surveys</Link>
            <ConfirmButton label="Withdraw my answers" question="Delete the answers you sent?" yesLabel="Withdraw" onConfirm={async () => {
              try { await surveys.withdraw(survey.id); setWithdrawn(true); } catch (x) { setErr(x instanceof Error ? x.message : "Could not withdraw"); }
            }} /></div>
          {err && <p role="alert" className="alert alert-error">{err}</p>}
        </section>
        <Discussion id={survey.id} />
      </div>
    );
  }
  return (
    <div className="stack">
      <form className="stack" onSubmit={submit} aria-label="Answer survey">
        <div className="notice stack" role="note"><p>{survey.privacy}</p><WhatAnonymousMeans survey={survey} /></div>
        {survey.questions.some((q) => q.type === "text") && <p className="small muted">In written answers, leave out names and details that could identify you.</p>}
        {survey.questions.map((q, i) => (
          <fieldset key={q.id} className="card stack fx-question">
            <legend id={`ans-${q.id}-l`}>{i + 1}. {q.text}{q.required ? "" : " (optional)"}</legend>
            <Input q={q} value={vals[q.id]} onChange={(v) => setVals({ ...vals, [q.id]: v })} />
          </fieldset>
        ))}
        {survey.audience === "agora" && (
          <section className="card stack" aria-label="Consent">
            <h2>Consent</h2>
            <p style={{ whiteSpace: "pre-wrap" }}>{survey.consent_text}</p>
            {survey.ethics?.approved && <p className="small muted">Ethics approval: {survey.ethics.board}, protocol {survey.ethics.protocol_id}{survey.ethics.institution ? `, ${survey.ethics.institution}` : ""}.</p>}
            <p className="small muted">Answers are erased {survey.retention_days} days after the survey closes.</p>
            <label className="check"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> I have read this and agree to take part</label>
          </section>
        )}
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        {reported && <p role="status" className="small">Report sent to Agora staff.</p>}
        <div className="row">
          <button className="btn btn-primary" disabled={busy || (survey.audience === "agora" && !consent)}>{busy ? "Sending…" : "Send answers"}</button>
          <AskButton label="Report" className="btn-sm btn-ghost" required prompt="What is wrong with this survey?" submitLabel="Send report"
            onSubmit={async (reason) => {
              try { await surveys.report(survey.id, reason); setReported(true); setErr(null); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send the report"); }
            }} />
        </div>
      </form>
      <Discussion id={survey.id} />
    </div>
  );
}
