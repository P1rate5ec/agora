"use client";
import { useId, useState, type FormEvent } from "react";
import { toast } from "@/components/kit";
import { tally, type InboxItem, type Outcome, type Warning } from "./client";
import { Problem, RadioSet, WordingSheet, errText } from "./parts";

const TRIED = [{ value: "yes", label: "Yes, we tried it" }, { value: "no", label: "No, we have not tried it" }] as const;
const OUTCOMES = [{ value: "worked", label: "It worked" }, { value: "could_not_reproduce", label: "We could not reproduce it" },
  { value: "mixed", label: "Mixed results" }] as const;

export function AnswerForm({ item, onDone, onCancel }: { item: InboxItem; onDone: (i: InboxItem) => void; onCancel: () => void }) {
  const id = useId();
  const [tried, setTried] = useState<"yes" | "no" | "">("");
  const [outcome, setOutcome] = useState<Outcome | "">("");
  const [note, setNote] = useState("");
  const [warnings, setWarnings] = useState<Warning[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function send(wordingOk: boolean) {
    setBusy(true);
    setErr(null);
    try {
      const text = note.trim();
      if (text && !wordingOk) {
        const found = await tally.checkNote(item.id, text);
        if (found.length) { setWarnings(found); return; }
      }
      const out = await tally.respond(item.id, { choice: "answer", tried: tried === "yes", ...(tried === "yes" && outcome ? { outcome } : {}),
        ...(text ? { note: text } : {}), wording_ok: wordingOk });
      setWarnings(null);
      toast({ message: "Answer sent without your group's name", tone: "success" });
      onDone(out);
    } catch (e) {
      setWarnings(null);
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!tried) { setErr("Choose whether your group tried it."); return; }
    if (tried === "yes" && !outcome) { setErr("Choose what happened."); return; }
    void send(false);
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Answer for the group" noValidate>
      <RadioSet legend="Has your group tried it?" name={`${id}-tried`} options={TRIED} value={tried} onChange={setTried} />
      {tried === "yes" && <RadioSet legend="What happened?" name={`${id}-outcome`} options={OUTCOMES} value={outcome} onChange={setOutcome} />}
      <div className="field">
        <label htmlFor={`${id}-note`}>Note (optional)</label>
        <span className="hint" id={`${id}-note-h`}>The asker reads this word for word. Leave out names, links and anything only your group would know.</span>
        <textarea id={`${id}-note`} rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} aria-describedby={`${id}-note-h`} />
      </div>
      <p className="notice" role="note">You answer for the whole group. An answer cannot be changed or taken back, because Agora does not record which answer is yours.</p>
      <Problem text={err} />
      <div className="row">
        <button className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send answer"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
      <WordingSheet warnings={warnings} sendLabel="Send as it is" busy={busy} onReword={() => setWarnings(null)} onSend={() => void send(true)} />
    </form>
  );
}
