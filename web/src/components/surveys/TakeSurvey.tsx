"use client";
import { formatDay } from "@/lib/format";
import { useState, type FormEvent } from "react";
import { Discussion } from "./Discussion";
import { surveys, type AnswerValue, type PublicSurvey, type Question } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { EmptyState } from "@/components/ui";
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

/** For someone who already answered: they can still withdraw while it is open, and join the discussion. */
export function AlreadyAnswered({ id }: { id: string }) {
  const [state, setState] = useState<"answered" | "withdrawn">("answered");
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="stack">
      <section className="card stack" aria-label="Already answered">
        <h2>{state === "withdrawn" ? "Your answers were withdrawn and deleted." : "You already answered this survey."}</h2>
        {state === "answered" && (
          <>
            <p className="small muted">Your answers are stored without your name, so they cannot be shown back to you. While the survey is open you can withdraw them, then answer again.</p>
            <div><ConfirmButton label="Withdraw my answers" question="Delete the answers you sent?" yesLabel="Withdraw"
              onConfirm={async () => { try { await surveys.withdraw(id); setState("withdrawn"); setErr(null); } catch (x) { setErr(x instanceof Error ? x.message : "Could not withdraw"); } }} /></div>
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

  if (withdrawn) return <EmptyState k="answer" text="Your answers were withdrawn and deleted." />;
  if (done) {
    return (
      <div className="stack">
        <section className="card stack" aria-label="Thank you">
          <h2>Thank you. Your answers were recorded anonymously.</h2>
          <p className="small muted">{done.until ? `You can withdraw them until ${formatDay(done.until)}.` : "You can withdraw them while the survey is open."}</p>
          <div><button type="button" className="btn btn-sm btn-danger" onClick={async () => {
            try { await surveys.withdraw(survey.id); setWithdrawn(true); } catch (x) { setErr(x instanceof Error ? x.message : "Could not withdraw"); }
          }}>Withdraw my answers</button></div>
          {err && <p role="alert" className="alert alert-error">{err}</p>}
        </section>
        <Discussion id={survey.id} />
      </div>
    );
  }
  return (
    <div className="stack">
      <form className="stack" onSubmit={submit} aria-label="Answer survey">
        <p className="notice" role="note">{survey.privacy}</p>
        {survey.raw_export && <p className="notice" role="note">The team may download anonymous answer rows (no name, account or time) after it closes.</p>}
        {survey.audience === "group" && <p className="small muted">The person who made the poll sees totals only after it closes. If everyone chooses the same option, the total shows that.</p>}
        {survey.questions.some((q) => q.type === "text") && <p className="small muted">In written answers, leave out names and details that could identify you. Your words are shown to the team as you type them.</p>}
        {survey.questions.map((q, i) => (
          <fieldset key={q.id} className="card stack">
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
