"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { PAGE, houseExam, type ExamDetail, type ExamItem } from "@/lib/api/houseExam";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { BottomSheet, Chips, toast } from "@/components/kit";
import { QuestionForm } from "./QuestionForm";
import { kindLabel, plural, useAct } from "./parts";

type Show = "draft" | "approved" | "retired";

function AnswerLine({ c }: { c: NonNullable<ExamItem["content"]> }) {
  const off = c.kind === "numeric" && c.tolerance ? ` (up to ${c.relative ? `${Number((c.tolerance * 100).toPrecision(6))}%` : c.tolerance} off is fine)` : "";
  return (
    <>
      <div><span className="ait-label">Right answer</span><p className="ait-text">{c.reference}{off}</p></div>
      {c.rubric && <div><span className="ait-label">Must contain</span><p className="ait-text">{c.rubric}</p></div>}
    </>
  );
}

function ItemCard({ exam, item, onChange }: { exam: ExamDetail; item: ExamItem; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const { busy, act, error } = useAct();
  const review = async (approve: boolean) => { if (await act(() => houseExam.review(exam.id, item.id, approve), approve ? "Approved. It is in the exam." : "Draft deleted.")) onChange(); };
  const c = item.content;
  return (
    <li className="card stack">
      <div className="row"><span className="tag">{kindLabel(item.kind)}</span>{item.drafted_by_ai && <span className="tag tag-ai">Drafted by AI</span>}{item.version > 1 && <span className="tag">Version {item.version}</span>}</div>
      {error}
      {editing && c ? (
        <QuestionForm label="Save and approve" start={c} submit={(q) => houseExam.review(exam.id, item.id, true, q)} onCancel={() => setEditing(false)} onDone={() => { toast("Approved. It is in the exam."); onChange(); }} />
      ) : c ? (
        <>
          <p className="ait-text"><strong>{c.question}</strong></p>
          <AnswerLine c={c} />
        </>
      ) : <p className="muted">The text of this question is no longer available.</p>}
      {!editing && item.status === "draft" && (
        <div className="row">
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || !c} onClick={() => void review(true)}>Approve</button>
          <button type="button" className="btn btn-sm" disabled={busy || !c} onClick={() => setEditing(true)}>Change, then approve</button>
          <ConfirmButton label="Delete draft" question="Delete this draft for good?" yesLabel="Delete" disabled={busy} onConfirm={() => review(false)} />
        </div>
      )}
      {item.status === "approved" && (
        <div><ConfirmButton label="Take out" question="Take this question out of future runs? Earlier results keep it." yesLabel="Take out" disabled={busy}
          onConfirm={async () => { if (await act(() => houseExam.retire(exam.id, item.id).then(() => true), "Taken out of future runs.")) onChange(); }} /></div>
      )}
    </li>
  );
}

function KeepForm({ exam, onDone }: { exam: ExamDetail; onDone: () => void }) {
  const [correct, setCorrect] = useState(true);
  const { busy, act, error } = useAct();
  async function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    if (await act(() => houseExam.keep(exam.id, { question: s("question"), answer: s("answer"), correct, correction: correct ? "" : s("correction") }), "Kept. It is in the exam.")) onDone();
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Keep a real question">
      <p className="small muted">Something you really asked an AI, and whether it got it right. It goes straight into the exam.</p>
      {error}
      <div className="field"><label htmlFor="kp-q">What you asked</label><textarea id="kp-q" name="question" rows={3} required maxLength={8000} /></div>
      <div className="field"><label htmlFor="kp-a">What the AI answered</label><textarea id="kp-a" name="answer" rows={3} required={correct} maxLength={4000} /></div>
      <label className="check"><input type="checkbox" checked={correct} onChange={(ev) => setCorrect(ev.target.checked)} /> That answer was right</label>
      {!correct && <div className="field"><label htmlFor="kp-c">The right answer</label><textarea id="kp-c" name="correction" rows={3} required maxLength={4000} /></div>}
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Keep as a question"}</button></div>
    </form>
  );
}

function DraftForm({ exam, onDone }: { exam: ExamDetail; onDone: (n: number) => void }) {
  const { busy, act, error } = useAct();
  const why = exam.ai_drafting.why_not;
  if (!exam.ai_drafting.available) {
    return why === "opt_in"
      ? <EmptyState k="proxy" title="AI features are off for you" text="Turn them on first; then the AI may read the notes you paste here." actions={[{ label: "Open AI settings", href: "/settings/feed#ai-h" }]} />
      : <p className="alert">AI cannot draft questions here right now: {why}.</p>;
  }
  async function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const made = await act(() => houseExam.draft(exam.id, String(new FormData(ev.currentTarget).get("text") ?? "")));
    if (made) onDone(made.length);
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Draft questions from notes">
      <p className="small muted">Paste minutes, a methods section or a decision log. Agora&rsquo;s AI reads it and drafts up to 5 questions. Nothing is used until someone in the group approves it.</p>
      {error}
      <div className="field"><label htmlFor="dr-t">Your material</label><textarea id="dr-t" name="text" rows={8} required maxLength={6000} /></div>
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Reading your material…" : "Draft questions"}</button></div>
      <p className="sr-only" role="status">{busy ? "The AI is drafting questions" : ""}</p>
    </form>
  );
}

const EMPTY: Record<Show, string> = { draft: "No draft waits for review.", approved: "No approved question yet.", retired: "No question was taken out." };
const SHEET = { write: "Write a question", keep: "Keep a real question", draft: "Draft questions from notes" } as const;

export function Questions({ exam, onChange }: { exam: ExamDetail; onChange: () => void }) {
  const [show, setShow] = useState<Show>(exam.questions.draft ? "draft" : "approved");
  const [sheet, setSheet] = useState<keyof typeof SHEET | null>(null);
  const [round, setRound] = useState(0);  // a sheet opened again while the last one still slides away starts empty
  const openSheet = (s: keyof typeof SHEET) => { setRound((n) => n + 1); setSheet(s); };
  const [offset, setOffset] = useState(0);
  const list = useApi(() => houseExam.items(exam.id, show, offset), [exam.id, show, offset]);
  const changed = () => { list.reload(); onChange(); };
  const close = (to: Show, msg?: string) => { setSheet(null); setOffset(0); setShow(to); if (msg) toast(msg); changed(); };
  return (
    <div className="stack">
      <div className="row">
        <button type="button" className="btn btn-sm btn-primary" onClick={() => openSheet("write")}>Write a question</button>
        <button type="button" className="btn btn-sm" onClick={() => openSheet("keep")}>Keep a real one</button>
        <button type="button" className="btn btn-sm" onClick={() => openSheet("draft")}>Draft from notes</button>
      </div>
      <Chips label="Which questions" value={show} onChange={(v) => { setShow(v as Show); setOffset(0); }}
        items={[{ id: "draft", label: "Drafts", count: exam.questions.draft }, { id: "approved", label: "In the exam", count: exam.questions.approved }, { id: "retired", label: "Taken out" }]} />
      <Async state={list}>
        {(rows) => rows.length === 0 ? <EmptyState k="question" text={EMPTY[show]} /> : (
          <ul className="ait-list" aria-label={show === "draft" ? "Drafts to review" : show === "approved" ? "Questions in the exam" : "Questions taken out"}>
            {rows.map((it) => <ItemCard key={it.id} exam={exam} item={it} onChange={changed} />)}
          </ul>
        )}
      </Async>
      {(offset > 0 || list.data?.length === PAGE) && (
        <nav className="row" aria-label="Pages of questions">
          <button type="button" className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Earlier</button>
          <button type="button" className="btn btn-sm" disabled={list.data?.length !== PAGE} onClick={() => setOffset(offset + PAGE)}>More</button>
        </nav>
      )}
      <p className="small muted">Only members of <Link href={`/chats/${encodeURIComponent(exam.group_id)}`}>{exam.group_name}</Link> can read these. Agora stores them encrypted and never uses them for anything else.</p>
      <BottomSheet open={sheet !== null} onClose={() => setSheet(null)} title={sheet ? SHEET[sheet] : ""} width={640}>
        {sheet === "write" && <QuestionForm key={round} label="Save as a draft" submit={(q) => houseExam.addItem(exam.id, q)} onDone={() => close("draft", "Saved as a draft. Approve it to use it.")} />}
        {sheet === "keep" && <KeepForm key={round} exam={exam} onDone={() => close("approved")} />}
        {sheet === "draft" && <DraftForm key={round} exam={exam} onDone={(n) => (n ? close("draft", `${plural(n, "draft")} to review.`) : toast({ message: "The AI found nothing usable in that text. Try a more detailed passage.", tone: "warning" }))} />}
      </BottomSheet>
    </div>
  );
}
