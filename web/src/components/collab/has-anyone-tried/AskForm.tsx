"use client";
import { useState, type FormEvent } from "react";
import { CardTitle, Select, toast } from "@/components/kit";
import { ListInput } from "@/components/ListInput";
import { tally, type Question, type Warning } from "./client";
import { Problem, WordingSheet, errText } from "./parts";

const KS = [3, 5, 10, 20];
const MAX = 2000;

/** Ask a question, or (with `replacing`) send a new wording of one: the old question and its answers are deleted. */
export function AskForm({ replacing, onAsked, onCancel }: { replacing?: Question | null; onAsked: () => void; onCancel?: () => void }) {
  const [text, setText] = useState(replacing?.text ?? "");
  const [tags, setTags] = useState<string[]>(replacing?.tags ?? []);
  const [k, setK] = useState(String(replacing?.k ?? 3));
  const [warnings, setWarnings] = useState<Warning[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function send(wordingOk: boolean) {
    setBusy(true);
    setErr(null);
    try {
      if (!wordingOk) {
        const found = await tally.checkQuestion([text.trim(), ...tags].join(" ; ").slice(0, MAX));
        if (found.length) { setWarnings(found); return; }
      }
      await tally.ask({ text: text.trim(), tags, k: Number(k), wording_ok: wordingOk, ...(replacing ? { replaces: replacing.id } : {}) });
      setWarnings(null);
      setText("");
      setTags([]);
      toast({ message: replacing ? "New wording sent. The old question is deleted." : "Question sent", tone: "success" });
      onAsked();
    } catch (e) {
      setWarnings(null);
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (text.trim().length < 10) { setErr("Write at least 10 characters."); return; }
    void send(false);
  }
  const ks = [...new Set([...KS, Number(k)])].sort((a, b) => a - b);
  return (
    <form className="card stack" onSubmit={submit} aria-label={replacing ? "Change the question" : "Ask a question"} noValidate>
      <CardTitle as="h2">{replacing ? "Change the question" : "Ask a question"}</CardTitle>
      {replacing && <p className="notice" role="note">Groups may already have answered the old wording, so this deletes the old question with its answers and sends a new one.</p>}
      <div className="field">
        <label htmlFor="hat-text">Your question</label>
        <span className="hint" id="hat-text-h">Describe the method, material or conditions. Leave out papers, people and labs, and anything that shows who you are.</span>
        <textarea id="hat-text" rows={4} maxLength={MAX} value={text} onChange={(e) => setText(e.target.value)} aria-describedby="hat-text-h" required
          placeholder="Has anyone tried staining frozen kelp sections at 4 °C overnight?" />
      </div>
      <ListInput id="hat-tags" label="Topics (optional)" hint="Words that help find the right groups." value={tags} onChange={setTags} max={10} />
      <div className="field">
        <label htmlFor="hat-k">Show the tally after</label>
        <Select id="hat-k" value={k} onChange={setK} options={ks.map((n) => ({ value: String(n), label: `${n} groups answered` }))} />
        <span className="hint">More groups means more privacy for them, and a longer wait for you.</span>
      </div>
      <details>
        <summary>What happens next</summary>
        <ul className="small" style={{ paddingLeft: 20 }}>
          <li>Agora sends your question to groups that work on something close to it. They are not told who asked.</li>
          <li>You are not told which groups were asked, or how many. Nobody may have been.</li>
          <li>The tally is checked once a day. The earliest result is tomorrow or the day after.</li>
          <li>The question ends after 30 days. You can end or delete it sooner. You can ask 5 questions a day.</li>
        </ul>
      </details>
      <Problem text={err} />
      <div className="row">
        <button className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : replacing ? "Send the new wording" : "Send question"}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
      <WordingSheet warnings={warnings} sendLabel="Send as it is" busy={busy} onReword={() => setWarnings(null)} onSend={() => void send(true)} />
    </form>
  );
}
