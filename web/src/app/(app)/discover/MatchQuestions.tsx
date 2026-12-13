"use client";
import { useEffect, useId, useState } from "react";
import { matching } from "@/lib/api";
import type { AnswerLevel, MatchAnswers } from "@/lib/api/matching";
import type { ApiState } from "@/lib/useApi";
import { SectionHeading, toast } from "@/components/kit";

const LEVELS: { value: AnswerLevel; label: string }[] = [
  { value: "matching", label: "Use for matching only (nobody sees it)" },
  { value: "shown", label: "Use for matching and show on my match cards" },
  { value: "off", label: "Keep, but do not use" },
];
const QUESTIONS = [
  { key: "offers", label: "What could you help someone with?", hint: "A method, an instrument, a data set, a skill. One per line." },
  { key: "wants", label: "What are you looking for?", hint: "The same kinds of thing. One per line." },
] as const;
type Key = (typeof QUESTIONS)[number]["key"];

const toLines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

/** The two matching questions (GET/PUT /matching/answers), each with its own choice of who the answer is for.
 * The section is optional: it shows nothing while it loads, when it fails, and when the server has the questions
 * switched off (the default). Nothing is sent until the member presses Save. */
export function MatchQuestions({ state, onSaved }: { state: ApiState<MatchAnswers>; onSaved: () => void }) {
  const data = state.data;
  const id = useId();
  const [text, setText] = useState<Record<Key, string>>({ offers: "", wants: "" });
  const [levels, setLevels] = useState<Record<Key, AnswerLevel>>({ offers: "matching", wants: "matching" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!data?.enabled) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the form starts from what the server has saved
    setText({ offers: (data.offers ?? []).join("\n"), wants: (data.wants ?? []).join("\n") });
    setLevels({ offers: data.levels?.offers ?? "matching", wants: data.levels?.wants ?? "matching" });
  }, [data]);

  if (state.error || !data?.enabled) return null;
  const max = data.limits?.items ?? 8;

  async function save() {
    setBusy(true);
    setError("");
    try {
      await matching.saveAnswers({ offers: toLines(text.offers), wants: toLines(text.wants), levels });
      toast({ message: "Saved. Your suggestions will take it into account.", tone: "success" });
      onSaved();
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : "Could not save your answers. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dc-saved" aria-labelledby={`${id}-h`}>
      <SectionHeading glyph="seek" id={`${id}-h`}>Help us find the right people</SectionHeading>
      <form className="dc-mq" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <p className="small muted dc-colleagues-note">
          Two optional questions. You choose, for each one, whether anybody can see your answer. An answer used for
          matching only is never shown, but it can be the reason someone appears in your suggestions or you in theirs.
        </p>
        {QUESTIONS.map((q) => (
          <div key={q.key} className="dc-mq-row">
            <label htmlFor={`${id}-${q.key}`}>{q.label}</label>
            <textarea id={`${id}-${q.key}`} className="input" value={text[q.key]} aria-describedby={`${id}-${q.key}-hint`}
              onChange={(e) => setText((t) => ({ ...t, [q.key]: e.target.value }))} />
            <span id={`${id}-${q.key}-hint`} className="small muted">{q.hint} Up to {max}.</span>
            <div className="dc-mq-level">
              <label htmlFor={`${id}-${q.key}-level`} className="small">Who is this for?</label>
              <select id={`${id}-${q.key}-level`} className="input" value={levels[q.key]}
                onChange={(e) => setLevels((l) => ({ ...l, [q.key]: e.target.value as AnswerLevel }))}>
                {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
              </select>
            </div>
          </div>
        ))}
        <div className="dc-mq-foot">
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving" : "Save answers"}</button>
          {error && <span role="alert" className="small alert-error">{error}</span>}
        </div>
      </form>
    </section>
  );
}
