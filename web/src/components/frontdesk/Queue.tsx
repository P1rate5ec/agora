"use client";
import { useState } from "react";
import { frontdesk, type Desk, type DeskQuestion, type QuestionStatus } from "@/lib/api/frontdesk";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { Chips, SectionHeading } from "@/components/kit";
import { Async, EmptyState } from "@/components/ui";
import { QuestionCard } from "./QuestionCard";

type Filter = "escalated" | "resolved" | "answered" | "dismissed";
const PAGE = 30;
const EMPTY: Record<Filter, { title: string; text: string }> = {
  escalated: { title: "Nothing waits for you", text: "New questions show up here, the longest wait first." },
  resolved: { title: "No answers yet", text: "Questions you answered or approved show up here." },
  answered: { title: "No AI answers", text: "Answers the AI gave by itself show up here, so you can check and correct them." },
  dismissed: { title: "Nothing set aside", text: "Questions you chose not to answer. You can still answer them later." },
};

/** The question queue. `focus` (from an alert) puts one question on top, whatever its state. */
export function Queue({ desk, focus, onChange }: { desk: Desk; focus: string | null; onChange: () => void }) {
  const [filter, setFilter] = useState<Filter>("escalated");
  const state = useApi(() => frontdesk.questions(desk.id, filter as QuestionStatus), [desk.id, filter]);
  const one = useApi<DeskQuestion | null>(() => (focus ? frontdesk.question(desk.id, focus).catch(() => null) : Promise.resolve(null)), [desk.id, focus]);
  const more = useAction();
  const [end, setEnd] = useState<Filter | null>(null);  // the list that has no older questions left
  const changed = (q: DeskQuestion) => {
    if (one.data?.id === q.id) one.setData(q);
    // The card stays, with its new state, so the author sees what happened; the next visit of the list leaves it out.
    state.setData((c) => (c ?? []).map((x) => (x.id === q.id ? q : x)));
    onChange();
  };
  const ai = desk.ai_answers_wanted || (desk.approved_count ?? 0) > 0;
  const chips: { id: Filter; label: string }[] = [{ id: "escalated", label: "Waiting" }, { id: "resolved", label: "Answered" }, ...(ai ? [{ id: "answered" as const, label: "Answered by AI" }] : []), { id: "dismissed", label: "Set aside" }];
  return (
    <div className="stack">
      {one.data && (
        <section className="stack" aria-label="The question you opened">
          <SectionHeading glyph="bell">The question you opened</SectionHeading>
          <QuestionCard key={one.data.id} desk={desk} q={one.data} onChange={changed} />
        </section>
      )}
      <Chips label="Which questions" value={filter} onChange={(v) => setFilter(v as Filter)} items={chips} />
      <Async state={state} empty={(l) => l.length === 0} emptyState={<EmptyState k="question" {...EMPTY[filter]} />}>
        {(list) => (
          <div className="stack">
            {list.filter((q) => q.id !== one.data?.id).map((q) => <QuestionCard key={q.id} desk={desk} q={q} onChange={changed} />)}
            {more.error && <p role="alert" className="alert alert-error small">{more.error}</p>}
            {list.length >= PAGE && end !== filter && (
              <button type="button" className="btn" disabled={more.busy} onClick={async () => {
                // Offsets count what still matches the filter on the server: cards that changed state since are not in it.
                const next = await more.run(() => frontdesk.questions(desk.id, filter as QuestionStatus, list.filter((q) => q.status === filter).length));
                if (!next) return;
                if (next.length < PAGE) setEnd(filter);
                state.setData((c) => [...(c ?? []), ...next.filter((n) => !(c ?? []).some((x) => x.id === n.id))]);
              }}>{more.busy ? "Loading…" : "Show more"}</button>
            )}
          </div>
        )}
      </Async>
    </div>
  );
}
