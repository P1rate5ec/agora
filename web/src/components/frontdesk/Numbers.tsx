"use client";
import { frontdesk, type Desk } from "@/lib/api/frontdesk";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { SectionHeading } from "@/components/kit";
import { Async, EmptyState } from "@/components/ui";
import "@/styles/desks.css";

/** How the desk is used: counts, never who asked. */
export function Numbers({ desk }: { desk: Desk }) {
  const state = useApi(() => frontdesk.stats(desk.id), [desk.id]);
  return (
    <Async state={state} empty={(s) => s.asked === 0}
      emptyState={<EmptyState k="point" title="No numbers yet" text="They appear when the first reader asks something." />}>
      {(s) => {
        const rows: [string, number][] = [["Questions asked", s.asked], ["Waiting for you", s.waiting_for_author], ["Answered by you", s.answered_by_author],
          ["Written with AI, sent by you", s.approved], ["Answered by AI alone", s.answered_by_desk], ["Shown on the page", s.published]];
        const ai = desk.ai_answers_wanted || s.approved > 0 || s.answered_by_desk > 0;
        return (
          <div className="stack">
            <dl className="kv">
              {rows.filter(([k]) => ai || !k.includes("AI")).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{formatNumber(v)}</dd></div>)}
            </dl>
            {s.top_unanswered_themes.length > 0 && (
              <section className="stack">
                <SectionHeading glyph="write">Words readers keep asking about</SectionHeading>
                <p className="small muted">Questions your notes could not settle. A note about these may save you time.</p>
                <ul className="cr-terms">{s.top_unanswered_themes.map((t) => <li key={t.term} className="tag">{t.term} · {t.count}</li>)}</ul>
              </section>
            )}
          </div>
        );
      }}
    </Async>
  );
}
