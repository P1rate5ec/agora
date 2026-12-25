"use client";
import type { Cell, QuestionResult, Results } from "@/lib/api/surveys";
import { EmptyState } from "@/components/ui";
import "@/styles/settle.css";

/** The same totals as a table, for screen readers and anyone who prefers numbers. */
function CellTable({ caption, cells }: { caption: string; cells: Cell[] }) {
  return (
    <details>
      <summary className="small">Show as a table</summary>
      <table className="small">
        <caption className="sr-only">{caption}</caption>
        <thead><tr><th scope="col">Choice</th><th scope="col">People</th></tr></thead>
        <tbody>{cells.map((c) => <tr key={String(c.option)}><th scope="row">{c.option}</th><td>{c.count === null ? c.label : c.count}</td></tr>)}</tbody>
      </table>
    </details>
  );
}

/** Bars for option counts. A hidden count arrives as `count: null` with a label ("fewer than 3", "18 or more"). */
function Bars({ cells, total }: { cells: Cell[]; total: number }) {
  // "18 or more": draw at least that much, so near agreement does not look like an empty bar.
  const least = (c: Cell) => c.count ?? Number(/^(\d+) or more/.exec(c.label ?? "")?.[1] ?? 0);
  return (
    <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {cells.map((c) => (
        <li key={String(c.option)}>
          <div className="spread small"><span>{c.option}</span><span className="muted">{c.count === null ? c.label : c.count}</span></div>
          <div className="progress" aria-hidden="true"><div style={{ width: total ? `${Math.round((least(c) / total) * 100)}%` : "0%" }} /></div>
        </li>
      ))}
    </ul>
  );
}

function QuestionBlock({ q }: { q: QuestionResult }) {
  return (
    <section className="card stack" aria-label={q.text}>
      <div className="spread"><h3>{q.text}</h3><span className="small muted">{q.answered ? `${q.answered} answers shown` : "nothing to show yet"}</span></div>
      {q.options && q.answered > 0 && <><Bars cells={q.options} total={q.answered} /><CellTable caption={q.text} cells={q.options} /></>}
      {(q.mean != null || q.median != null) && (
        <dl className="kv">
          {q.mean != null && <div><dt>Mean</dt><dd>{q.mean}</dd></div>}
          {q.median != null && <div><dt>Median</dt><dd>{q.median}</dd></div>}
          {q.q1 != null && q.q3 != null && <div><dt>Middle half</dt><dd>{q.q1} to {q.q3}</dd></div>}
        </dl>
      )}
      {q.agreed && <p className="small">Everyone, or nearly everyone, gave the same number. It is not shown, because it would tell you what single people answered.</p>}
      {!!q.answers?.length && <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Written answers, in random order">{q.answers.map((a, i) => <li key={i} className="notice settle-pre">{a}</li>)}</ul>}
      {q.withheld ? <p className="small muted">{q.answered ? "A few more answers to this question are held back" : "Answers to this question are held back"}: fewer than 5 people gave them, which is too few to show safely.</p>
        : !q.answered && <p className="small muted">Nobody answered this question.</p>}
    </section>
  );
}

export function ResultsView({ results }: { results: Results }) {
  if (!results.released) return <EmptyState k="wait" text={results.message} />;
  return (
    <div className="stack">
      <p className="small muted">
        Totals from {results.responses} people.{results.updates_in_batches_of ? ` New answers join ${results.updates_in_batches_of} or more at a time, so no single one can be singled out.` : ""}
        {" "}Counts that would give one or two people away are not shown exactly. You cannot see who answered what.
      </p>
      {results.left_out && <p className="notice" role="note">Some answers are left out: someone withdrew, so the small group they were counted in is hidden too. Otherwise the difference would show what they had said.</p>}
      {results.questions.map((q) => <QuestionBlock key={q.id} q={q} />)}
    </div>
  );
}
