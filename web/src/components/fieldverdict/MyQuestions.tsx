"use client";
import { useState, type FormEvent } from "react";
import { fieldVerdict, type MyQuestion, type Standing } from "@/lib/api/fieldVerdict";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { BottomSheet, Select } from "@/components/kit";
import { useAct } from "../houseexam/parts";
import { fieldName, plural } from "./parts";

const STATUS: Record<MyQuestion["status"], string> = { active: "Being judged", paused: "Paused by judges", retired: "Ended" };

function AddQuestion({ fields, onDone, onCancel }: { fields: string[]; onDone: () => void; onCancel: () => void }) {
  const [field, setField] = useState(fields[0] ?? "");
  const [check, setCheck] = useState(false);
  const { busy, act, error } = useAct();
  async function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    if (await act(() => fieldVerdict.addQuestion({ field, text: s("text"), is_gold: check, decoy: check ? s("decoy") : "" }).then(() => true), "Added. Answers come in when staff next collect them.")) onDone();
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Add a question">
      {error}
      <div className="field"><label htmlFor="fq-f">Field</label><Select id="fq-f" value={field} onChange={setField} options={fields.map((f) => ({ value: f, label: fieldName(f) }))} /></div>
      <div className="field"><label htmlFor="fq-t">Your question</label><textarea id="fq-t" name="text" rows={5} required maxLength={8000} aria-describedby="fq-h" />
        <span id="fq-h" className="small muted">A real question from your work that an expert could judge the answer to. Leave out names, patient details and anything confidential: the AI models that take part and other judges in your field will read it.</span></div>
      <label className="check"><input type="checkbox" checked={check} onChange={(ev) => setCheck(ev.target.checked)} /> Use it as an attention check (I add an answer that is clearly wrong)</label>
      {check && <div className="field"><label htmlFor="fq-d">A clearly wrong answer</label><textarea id="fq-d" name="decoy" rows={3} required maxLength={8000} />
        <span className="small muted">Any practitioner should see that it is wrong. It shows which judges read carefully.</span></div>}
      <div className="row"><button className="btn btn-primary" disabled={busy}>{busy ? "Adding…" : "Add question"}</button><button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  );
}

function Row({ q, onChange }: { q: MyQuestion; onChange: () => void }) {
  const { busy, act, error } = useAct();
  return (
    <li className="card stack">
      <div className="spread"><span className="small muted">{fieldName(q.field)} · {plural(q.votes, "vote")}{q.is_gold ? " · attention check" : ""}{q.status !== "retired" ? ` · ends ${formatDay(q.retire_at)}` : ""}</span><StatusTag status={q.status} label={STATUS[q.status]} /></div>
      <p className="ait-text">{q.text}</p>
      {q.status === "paused" && <p className="alert alert-warning">Two judges said it is unclear or names someone, so it is no longer shown. Retire it and add a clearer one.</p>}
      {error}
      <div className="row">
        {q.status !== "retired" && <ConfirmButton danger={false} label="Retire" question="End this question? The models' answers are deleted; votes already given still count." yesLabel="Retire" disabled={busy}
          onConfirm={async () => { if (await act(() => fieldVerdict.retire(q.id).then(() => true), "Retired.")) onChange(); }} />}
        <ConfirmButton label="Delete" question="Delete the question and the models' answers for good?" yesLabel="Delete" disabled={busy}
          onConfirm={async () => { if (await act(() => fieldVerdict.erase(q.id).then(() => true), "Deleted.")) onChange(); }} />
      </div>
    </li>
  );
}

export function MyQuestions({ me, onChange }: { me: Standing; onChange: () => void }) {
  const list = useApi(() => fieldVerdict.questions(), []);
  const [adding, setAdding] = useState(false);
  const changed = () => { list.reload(); onChange(); };
  return (
    <div className="stack">
      <p>Questions come from people who do the work. Each one runs for about 90 days and is never published.</p>
      {me.verified_fields.length ? <div><button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Add a question</button></div>
        : <p className="alert">You can add questions once Agora has confirmed a paper of yours in the field.</p>}
      <Async state={list}>
        {(rows) => rows.length === 0 ? <EmptyState k="question" text="You have not added a question yet." /> : <ul className="ait-list" aria-label="My questions">{rows.map((q) => <Row key={q.id} q={q} onChange={changed} />)}</ul>}
      </Async>
      <BottomSheet open={adding} onClose={() => setAdding(false)} title="Add a question" width={640}>
        <AddQuestion fields={me.verified_fields} onCancel={() => setAdding(false)} onDone={() => { setAdding(false); changed(); }} />
      </BottomSheet>
    </div>
  );
}
