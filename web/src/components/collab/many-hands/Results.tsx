"use client";
import Link from "next/link";
import { Async } from "@/components/ui";
import { useApi } from "@/lib/useApi";
import { manyhands, type FieldSummary, type Results as Data } from "./api";
import { day } from "./text";

const num = (n: number | null | undefined) => (n === null || n === undefined ? "–" : new Intl.NumberFormat("en", { maximumSignificantDigits: 6 }).format(n));

function Scroll({ label, children }: { label: string; children: React.ReactNode }) {
  return <div role="region" aria-label={label} tabIndex={0} style={{ overflowX: "auto" }}>{children}</div>;
}

function Field({ name, s }: { name: string; s: FieldSummary }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      <td>{s.n}</td>
      <td>
        {s.counts ? Object.entries(s.counts).map(([k, v]) => `${k}: ${v}`).join(", ") + (s.other_values ? `, others: ${s.other_values}` : "")
          : s.n ? `mean ${num(s.mean)}, SD ${num(s.sd)}, from ${num(s.min)} to ${num(s.max)}; mean of lab means ${num(s.mean_of_lab_means)}` : "no values"}
      </td>
    </tr>
  );
}

function Pooled({ r }: { r: Data }) {
  const p = r.pooled;
  const numeric = Object.entries(p.fields).filter(([, f]) => !f.counts).map(([n]) => n);
  return (
    <div className="stack">
      <p className="small muted">{p.rows} rows from {p.labs} labs, released {day(r.released_at)}.</p>
      <Scroll label="Pooled table">
        <table><caption className="hint">All labs together</caption>
          <thead><tr><th scope="col">Field</th><th scope="col">Values</th><th scope="col">Summary</th></tr></thead>
          <tbody>{Object.entries(p.fields).map(([n, s]) => <Field key={n} name={n} s={s} />)}</tbody></table>
      </Scroll>
      <Scroll label="Results by lab">
        <table><caption className="hint">By lab</caption>
          <thead><tr><th scope="col">Lab</th><th scope="col">Rows</th>{numeric.map((n) => <th key={n} scope="col">Mean {n}</th>)}</tr></thead>
          <tbody>{Object.entries(p.per_lab).map(([lab, d]) => (
            <tr key={lab}><th scope="row">{lab}{p.late_labs.includes(lab) ? " (late)" : ""}</th><td>{d.rows}</td>
              {numeric.map((n) => <td key={n}>{num(d[`${n}_mean`])}</td>)}</tr>
          ))}</tbody></table>
      </Scroll>
      <h3>Authors, in the agreed order</h3>
      <ol>{p.authors.map((a, i) => <li key={i}>{a.name}{a.lab ? ` (${a.lab})` : " (proposer)"}</li>)}</ol>
      {!!p.acknowledged.length && <p>Thanked, not authors (returned after the deadline): {p.acknowledged.map((a) => `${a.name} (${a.lab})`).join(", ")}.</p>}
      <h3>Declared deviations</h3>
      {Object.keys(p.deviations).length === 0 ? <p>None declared.</p>
        : <ul>{Object.entries(p.deviations).map(([lab, list]) => <li key={lab}><strong>{lab}</strong>: {list.join("; ")}</li>)}</ul>}
      {r.manuscript_id && <p><Link href="/publishing">A draft paper was started in Publishing</Link> in the proposer&apos;s group.</p>}
    </div>
  );
}

export function Results({ id }: { id: string }) {
  const results = useApi(() => manyhands.results(id), [id]);
  return (
    <section className="stack" aria-labelledby="mh-results">
      <h2 id="mh-results" className="gh">Pooled results</h2>
      <Async state={results}>{(r) => <Pooled r={r} />}</Async>
    </section>
  );
}
