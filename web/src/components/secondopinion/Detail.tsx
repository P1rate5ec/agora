"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { REPORT_REASONS, secondopinion, type Answer, type Escalation } from "@/lib/api/secondopinion";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader, StatusTag } from "@/components/ui";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { BottomSheet, Select, toast } from "@/components/kit";
import { When } from "@/lib/format/When";
import { formatAbsolute } from "@/lib/format";
import { AskForm, Sent } from "./AskForm";
import { Expander, PersonLine } from "@/components/discovery/parts";
import { HISTORY, STATE_LABELS, endedText, questionText, timeline } from "./labels";
import { Rate } from "./Rate";

/** Runs one action, shows what went wrong, and reloads so the buttons match what the server accepts now. */
type Act = (fn: () => Promise<unknown>, done?: string) => Promise<void>;

export function Detail({ id }: { id: string }) {
  const state = useApi(() => secondopinion.get(id), [id]);
  const [error, setError] = useState<string | null>(null);
  const act: Act = async (fn, done) => {
    setError(null);
    try {
      await fn();
      if (done) toast(done);
    } catch (x) {
      setError(x instanceof Error ? x.message : "That did not work.");
    }
    state.reload();
  };
  return (
    <>
      <PageHeader title="Second opinion" back={{ href: "/second-opinion", label: "Second Opinion" }} />
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <Async state={state} skeleton="card" skeletonCount={2}>
        {(e) => (
          <div className="stack">
            {e.role === "requester" ? <Requester esc={e} act={act} /> : <Helper esc={e} act={act} />}
            {e.actions.includes("report") && <Report id={e.id} act={act} />}
          </div>
        )}
      </Async>
    </>
  );
}

function Question({ esc }: { esc: Escalation }) {
  return (
    <section className="card mp-card" aria-label="The question">
      <div className="row small muted">
        <StatusTag status={esc.state} label={STATE_LABELS[esc.state]} />
        {esc.confidential && <span className="tag">Confidential</span>}
        {esc.created_at && <span>Asked <When at={esc.created_at} /></span>}
      </div>
      <p className="so-text so-question">{questionText(esc)}</p>
      {esc.closed_note && <p className="muted">{esc.closed_note} There is nothing left for you to do.</p>}
    </section>
  );
}

function AnswerCard({ a, mine }: { a: Answer; mine?: boolean }) {
  const r = a.responder;
  return (
    <section className="card stack" aria-label="The answer">
      <h2>{mine ? "Your answer" : "Answer"}</h2>
      {!mine && (
        <PersonLine id={r.user_id} name={r.display_name}>
          {a.step === "team" ? "A teammate" : r.verified ? "A verified expert" : "A member"}
          {!!r.evidence?.relevant_works && ` · ${r.evidence.relevant_works} related paper${r.evidence.relevant_works === 1 ? "" : "s"}`}
        </PersonLine>
      )}
      <p className="so-text">{a.text ?? a.withheld}</p>
      {a.confidence !== null && <p className="small muted">How sure: {Math.round(a.confidence * 100)}%</p>}
      {a.references.length > 0 && (
        <ul className="small" aria-label="Sources">{a.references.map((x, i) => <li key={i} className="so-ref">{x}</li>)}</ul>
      )}
      {!mine && <p className="notice">A person&rsquo;s opinion to check, not professional, medical or legal advice.</p>}
    </section>
  );
}

function Requester({ esc, act }: { esc: Escalation; act: Act }) {
  const open = ["team", "experts", "claimed"].includes(esc.state);
  return (
    <>
      <Question esc={esc} />
      {(open || esc.state === "answered") && (
        <ol className="so-steps" aria-label="Progress">
          {timeline(esc).filter((s) => s.status !== "skipped").map((s) => (
            <li key={s.label} data-status={s.status} aria-current={s.status === "now" ? "step" : undefined}>{s.label}</li>
          ))}
        </ol>
      )}
      {open && esc.step_deadline && <p className="small muted" role="status">{esc.state === "claimed" ? "They have until " : "This step lasts until "}{formatAbsolute(esc.step_deadline)}.</p>}
      {esc.answer && <AnswerCard a={esc.answer} />}
      {esc.actions.includes("accept") && (
        <section className="card stack" aria-label="Your decision">
          <p>Did this answer your question?{esc.review_until && ` If you do nothing, it counts as accepted on ${formatAbsolute(esc.review_until)}.`}</p>
          <div className="row">
            <ConfirmButton className="btn-primary" danger={false} label="Accept" question="Accept this answer?" yesLabel="Accept" onConfirm={() => act(() => secondopinion.accept(esc.id, true), "Accepted")} />
            <AskButton label="Refuse" prompt="Why? (optional)" submitLabel="Refuse answer" onSubmit={(reason) => act(() => secondopinion.accept(esc.id, false, reason), "Refused")} />
          </div>
        </section>
      )}
      {esc.accepted_by === "auto" && <p className="small muted">Accepted automatically after three days without a reply.</p>}
      {esc.actions.includes("helpful") && (
        <Rate onRate={(yes, named, note) => act(() => secondopinion.helpful(esc.id, yes, named, note), yes ? "Thanks noted" : "Noted")} />
      )}
      {["expired", "cancelled", "rejected"].includes(esc.state) && <NextSteps esc={esc} />}
      {esc.actions.includes("cancel") && (
        <ConfirmButton label="Cancel question" question="Stop asking for an answer?" yesLabel="Cancel it" onConfirm={() => act(() => secondopinion.cancel(esc.id), "Cancelled")} />
      )}
      <History id={esc.id} key={esc.state} />
    </>
  );
}

function NextSteps({ esc }: { esc: Escalation }) {
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState<Escalation | null>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(esc.question ?? "");
      toast("Question copied");
    } catch {
      toast("Could not copy. Select the question and copy it.");
    }
  }
  return (
    <section className="card stack" aria-label="What you can do next">
      <h2>{esc.state === "expired" ? "No one was available" : "What next?"}</h2>
      {esc.state === "expired" && <p>{endedText(esc.ended_why)}</p>}
      <p className="small">Ask again with more time or a wider net, or post it to Q&amp;A yourself. Nothing is posted for you{esc.confidential ? ", and this question is confidential: remove anything private first" : ""}.</p>
      <div className="row">
        <button type="button" className="btn btn-primary" onClick={() => { setSent(null); setAsking(true); }}>Ask again</button>
        <button type="button" className="btn" onClick={copy}>Copy question</button>
        <Link className="btn" href="/questions/ask">Write a Q&amp;A post</Link>
      </div>
      <BottomSheet open={asking} onClose={() => setAsking(false)} title="Ask again">
        {sent ? <Sent esc={sent} /> : <AskForm context={{ contextKind: "other" }} initialQuestion={esc.question ?? ""} onSent={setSent} onCancel={() => setAsking(false)} />}
      </BottomSheet>
    </section>
  );
}

function Helper({ esc, act }: { esc: Escalation; act: Act }) {
  const [agree, setAgree] = useState(false);
  return (
    <>
      <Question esc={esc} />
      {esc.state === "closed" && <p className="muted">Someone else took it, or it ended. There is nothing to do. If it opens again, we tell you.</p>}
      {esc.actions.includes("claim") && (
        <section className="card stack" aria-label="Take this question">
          {esc.requires_confidentiality && (
            <label className="check"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> I will keep what I read confidential</label>
          )}
          <p className="small muted">If you take it, you have two hours to answer. First to take it gets it.</p>
          <div className="row">
            <button type="button" className="btn btn-primary" disabled={!!esc.requires_confidentiality && !agree} onClick={() => act(() => secondopinion.claim(esc.id, agree))}>I&rsquo;ll answer</button>
            <button type="button" className="btn" onClick={() => act(() => secondopinion.decline(esc.id), "Passed")}>Not for me</button>
          </div>
        </section>
      )}
      {esc.actions.includes("answer") && (
        <>
          {esc.step_deadline && <p className="small" role="status">Answer by {formatAbsolute(esc.step_deadline)}.</p>}
          <AnswerForm id={esc.id} act={act} />
          <ConfirmButton label="Give it back" danger={false} className="btn-sm btn-ghost" question="Let someone else answer?" yesLabel="Give it back" onConfirm={() => act(() => secondopinion.release(esc.id), "Given back")} />
        </>
      )}
      {esc.role === "helper" && esc.answer && <AnswerCard a={esc.answer} mine />}
      {esc.role === "helper" && esc.helpful === true && <p className="notice">The person who asked says it helped.</p>}
    </>
  );
}

const SURE = [{ value: "", label: "Prefer not to say" }, { value: "0.9", label: "Very sure" }, { value: "0.7", label: "Fairly sure" }, { value: "0.4", label: "A guess" }];

function AnswerForm({ id, act }: { id: string; act: Act }) {
  const [text, setText] = useState("");
  const [sure, setSure] = useState("");
  const [refs, setRefs] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    await act(() => secondopinion.answer(id, {
      text: text.trim(), confidence: sure ? Number(sure) : undefined,
      references: refs.split("\n").map((r) => r.trim()).filter(Boolean).slice(0, 20),
    }), "Answer sent");
    setBusy(false);
  }
  return (
    <form className="card stack" onSubmit={submit} aria-label="Write your answer">
      <div className="field"><label htmlFor="so-a">Your answer</label>
        <textarea id="so-a" rows={8} maxLength={20000} required value={text} onChange={(e) => setText(e.target.value)} /></div>
      <div className="field"><label htmlFor="so-s">How sure are you?</label>
        <Select id="so-s" value={sure} onChange={setSure} options={SURE} /></div>
      <div className="field"><label htmlFor="so-r">Sources (optional, one per line)</label>
        <textarea id="so-r" rows={3} value={refs} onChange={(e) => setRefs(e.target.value)} /></div>
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>{busy ? "Sending…" : "Send answer"}</button></div>
    </form>
  );
}

function Report({ id, act }: { id: string; act: Act }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<string>(REPORT_REASONS[0].value);
  const [details, setDetails] = useState("");
  return (
    <>
      <div className="row"><button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(true)}>Report</button></div>
      <BottomSheet open={open} onClose={() => setOpen(false)} title="Report this">
        <form className="stack" aria-label="Report" onSubmit={async (e) => {
          e.preventDefault();
          await act(() => secondopinion.report(id, reason, details.trim()), "Sent to the moderators");
          setOpen(false);
        }}>
          <div className="field"><label htmlFor="so-why">What is wrong?</label>
            <Select id="so-why" value={reason} onChange={setReason} options={[...REPORT_REASONS]} /></div>
          <div className="field"><label htmlFor="so-det">Details (optional)</label>
            <textarea id="so-det" rows={3} maxLength={1800} value={details} onChange={(e) => setDetails(e.target.value)} /></div>
          <div className="row"><button type="submit" className="btn btn-primary">Send report</button></div>
        </form>
      </BottomSheet>
    </>
  );
}

function History({ id }: { id: string }) {
  const rows = useApi(() => secondopinion.history(id), [id]);
  if (!rows.data?.length) return null;
  return (
    <Expander label="History" hint={`${rows.data.length} ${rows.data.length === 1 ? "step" : "steps"}`}>
      <ul className="so-list small">
        {rows.data.map((r, i) => <li key={i}>{HISTORY[r.action] ?? "Updated"} · <When at={r.at} /></li>)}
      </ul>
    </Expander>
  );
}
