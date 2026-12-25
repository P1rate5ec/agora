"use client";
import type { Cell, QuestionResult, Results } from "@/lib/api/surveys";
import { EmptyState } from "@/components/ui";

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

/** Bars for option counts. Small cells arrive from the API as `count: null` with a label ("fewer than 3"). */
function Bars({ cells, total }: { cells: Cell[]; total: number }) {
  return (
    <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {cells.map((c) => (
        <li key={String(c.option)}>
          <div className="spread small"><span>{c.option}</span><span className="muted">{c.count === null ? c.label : c.count}</span></div>
          <div className="progress" aria-hidden="true"><div style={{ width: c.count === null || !total ? "0%" : `${Math.round((c.count / total) * 100)}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

function QuestionBlock({ q, responses }: { q: QuestionResult; responses: number }) {
  return (
    <section className="card stack" aria-label={q.text}>
      <div className="spread"><h3>{q.text}</h3><span className="small muted">{q.answered} answered</span></div>
      {q.options && <><Bars cells={q.options} total={responses} /><CellTable caption={q.text} cells={q.options} /></>}
      {(q.type === "scale" || q.type === "number") && (
        <dl className="kv">
          {q.mean != null && <div><dt>Mean</dt><dd>{q.mean}</dd></div>}
          {q.median != null && <div><dt>Median</dt><dd>{q.median}</dd></div>}
          {q.q1 != null && q.q3 != null && <div><dt>Middle half</dt><dd>{q.q1} to {q.q3}</dd></div>}
          {q.type === "number" && q.mean == null && <div><dt>Summary</dt><dd className="muted">Too few answers to summarise safely</dd></div>}
        </dl>
      )}
      {q.answers && (q.answers.length
        ? <ul className="stack" aria-label="Text answers (shuffled, unattributed)">{q.answers.map((a, i) => <li key={i} className="notice">{a}</li>)}</ul>
        : <p className="small muted">{q.withheld ? "Written answers are held back until at least 5 people have written one." : "No text answers."}</p>)}
    </section>
  );
}

export function ResultsView({ results }: { results: Results }) {
  if (!results.released) return <EmptyState k="wait" text={results.message} />;
  return (
    <div className="stack">
      <p className="small muted">
        Totals from {results.responses} answers.{results.updates_in_batches_of ? ` Updates in batches of ${results.updates_in_batches_of} so no single answer can be singled out.` : ""}
        {" "}Options chosen by one or two people show as &ldquo;fewer than 3&rdquo;. Nobody, including you, can see who answered what.
      </p>
      {results.left_out && <p className="notice" role="note">Some answers are left out: someone withdrew, so the small group they were counted in is hidden to protect them.</p>}
      {results.questions.map((q) => <QuestionBlock key={q.id} q={q} responses={results.responses} />)}
    </div>
  );
}
