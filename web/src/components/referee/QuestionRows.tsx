"use client";
import { useState } from "react";
import { referee, type RefereeInfo, type ScreenResult } from "@/lib/api/referee";

const WHY: Record<string, string> = {
  "open question word": "Ask something that can be answered with yes or no.",
  "asks for content": "The referee never repeats what it read. Ask a yes or no question about it.",
  "character-level probing": "Questions about single letters or digits would leak the text.",
  "prefix/suffix probing": "Questions about how something starts or ends would leak it.",
  "numeric bisection": "Comparing with a number could be repeated until the number is known.",
  "credential probing": "Do not ask about passwords or keys.",
  "exact-string probing": "Do not ask about exact words. Ask about the meaning.",
  "instruction tampering": "This reads like an instruction to the referee.",
  "markup or links": "Leave out links and special characters.",
  "uses hidden or look-alike characters": "This contains hidden or unusual characters. Type it again.",
  "must be a yes/no question (start with Do/Does/Is/Are/Can/Has/...)": "Start with a word like Do, Does, Is, Are, Can or Has.",
  "must be a single question ending with '?'": "Write one question that ends with a question mark.",
  "either/or questions are not yes/no": "Ask about one thing at a time, without \"or\".",
  "asked twice": "This is the same as another question.",
};
const plain = (r: string) => WHY[r] ?? r.charAt(0).toUpperCase() + r.slice(1) + ".";

/** One box per question. `check()` asks the server about all of them and shows what is wrong under each. */
export function useQuestions(start: string[]) {
  const [rows, setRows] = useState<string[]>(start.length ? start : [""]);
  const [result, setResult] = useState<ScreenResult | null>(null);
  const set = (next: string[]) => { setRows(next); setResult(null); };
  const filled = rows.map((r) => r.trim()).filter(Boolean);
  async function check(): Promise<boolean> {
    if (!filled.length) return false;
    set(filled);
    const r = await referee.screen(filled);
    setResult(r);
    return r.ok;
  }
  return { rows, set, filled, result, check };
}

export function QuestionRows({ q, info }: { q: ReturnType<typeof useQuestions>; info: Pick<RefereeInfo, "max_questions" | "max_question_chars"> }) {
  const { rows, set, result } = q;
  return (
    <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend style={{ padding: 0, marginBottom: 6 }}>Questions for the referee (yes or no, at most {info.max_questions})</legend>
      {rows.map((text, i) => {
        const bad = result?.problems[String(i)];
        const note = result?.notes[`q${i + 1}`];
        return (
          <div key={i} className="field">
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input aria-label={`Question ${i + 1}`} value={text} maxLength={info.max_question_chars} aria-invalid={!!bad} aria-describedby={bad || note ? `rq-${i}` : undefined}
                placeholder="Do our two project plans overlap?" style={{ flex: 1, minWidth: 0 }} onChange={(e) => set(rows.map((r, k) => (k === i ? e.target.value : r)))} />
              {rows.length > 1 && <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove question ${i + 1}`} onClick={() => set(rows.filter((_, k) => k !== i))}>Remove</button>}
            </div>
            {bad ? <p id={`rq-${i}`} role="alert" className="small alert-error-text">{bad.map(plain).join(" ")}</p>
              : note ? <p id={`rq-${i}`} className="small muted">{note}</p> : null}
          </div>
        );
      })}
      {rows.length < info.max_questions && <div><button type="button" className="btn btn-sm" onClick={() => set([...rows, ""])}>Add a question</button></div>}
    </fieldset>
  );
}
