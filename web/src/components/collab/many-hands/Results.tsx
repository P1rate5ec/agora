"use client";
import Link from "next/link";
import { Async } from "@/components/ui";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { manyhands, type FieldSummary, type Results as Data, type Study } from "./api";
import { fieldList } from "./data";
import { day } from "./text";

const num = (n: number | null | undefined) => (n === null || n === undefined ? "–" : new Intl.NumberFormat("en", { maximumSignificantDigits: 6 }).format(n));

const TABLE = { borderCollapse: "separate", borderSpacing: "14px 4px", textAlign: "left" } as const;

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

/** A stored object loses its key order, so fields follow the study's data format and labs go by name. */
function Pooled({ r, study }: { r: Data; study: Study }) {
  const p = r.pooled;
  const fields = fieldList(study.data_schema).map(([n]) => [n, p.fields[n]] as const).filter((x): x is [string, FieldSummary] => !!x[1]);
  const numeric = fields.filter(([, f]) => !f.counts).map(([n]) => n);
  const labs = Object.entries(p.per_lab).sort(([a], [b]) => a.localeCompare(b));
  return (
    <div className="stack">
      <p className="small muted">{p.rows} rows from {p.labs} labs, released {day(r.released_at)}.</p>
      <Scroll label="Pooled table">
        <table style={TABLE}><caption className="hint">All labs together</caption>
          <thead><tr><th scope="col">Field</th><th scope="col">Values</th><th scope="col">Summary</th></tr></thead>
          <tbody>{fields.map(([n, s]) => <Field key={n} name={n} s={s} />)}</tbody></table>
      </Scroll>
      <Scroll label="Results by lab">
        <table style={TABLE}><caption className="hint">By lab</caption>
          <thead><tr><th scope="col">Lab</th><th scope="col">Rows</th>{numeric.map((n) => <th key={n} scope="col">Mean {n}</th>)}</tr></thead>
          <tbody>{labs.map(([lab, d]) => (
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
      {r.manuscript_id && <DraftPaper study={study} />}
    </div>
  );
}

/** Only the proposer's group can open the draft, so only the proposer gets a link. */
function DraftPaper({ study }: { study: Study }) {
  const mine = useApi(() => (study.you.role === "proposer" ? groups.mine() : Promise.resolve([])), [study.you.role]);
  if (study.you.role !== "proposer") return <p>The proposer&apos;s group has a draft paper for this study.</p>;
  const group = mine.data?.find((g) => g.id === study.group_id)?.name ?? "your group";
  return <p>A draft paper was started. <Link href="/publishing">Open Publishing</Link> and choose {group} to write it.</p>;
}

export function Results({ study }: { study: Study }) {
  const id = study.id;
  const results = useApi(() => manyhands.results(id), [id]);
  return (
    <section className="stack" aria-labelledby="mh-results">
      <h2 id="mh-results" className="gh">Pooled results</h2>
      <Async state={results}>{(r) => <Pooled r={r} study={study} />}</Async>
    </section>
  );
}
