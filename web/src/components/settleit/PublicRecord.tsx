"use client";
import "@/styles/settle.css";
import { useState } from "react";
import { settleit, type SettlePage } from "@/lib/api/settleit";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { AskButton } from "@/components/Confirm";
import { useAction } from "./parts";

function meaning(outcome: string, p: SettlePage): string {
  if (outcome === "supports_a") return `Supports ${p.claims_and_predictions.A.name}`;
  if (outcome === "supports_b") return `Supports ${p.claims_and_predictions.B.name}`;
  return outcome === "inconclusive" ? "Inconclusive" : "Another result";
}

function ReportRecord({ id }: { id: string }) {
  const [sent, setSent] = useState(false);
  const { run, problem } = useAction(() => setSent(true));
  if (sent) return <p className="small muted" role="status">Reported. Moderators will look.</p>;
  return (
    <div>
      {problem}
      <AskButton label="Report this record" className="btn-sm btn-ghost" required prompt="What is wrong? For example, it names someone." submitLabel="Send report"
        onSubmit={async (text) => { await run(() => settleit.report(id, text)); }} />
    </div>
  );
}

export function PublicRecord({ id }: { id: string }) {
  const state = useApi(() => settleit.published(id), [id]);
  return (
    <div className="fx">
      <PageHeader title={state.data?.topic ?? "Published record"} topBarTitle="Record" showTitleOnPhone back={{ href: "/settle-it", label: "Settle It" }} />
      <Async state={state}>
        {(p) => (
          <div className="stack">
            {(["A", "B"] as const).map((s) => (
              <section key={s} className="card stack">
                <h2>{p.claims_and_predictions[s].name}</h2>
                <p><strong>Claimed:</strong> {p.claims_and_predictions[s].claim}</p>
                <p><strong>Predicted:</strong> {p.claims_and_predictions[s].prediction}</p>
                <p><strong>Would change their mind:</strong> {p.claims_and_predictions[s].would_change_mind}</p>
              </section>
            ))}
            {p.agreed_test && (
              <section className="card stack">
                <h2>The agreed test</h2>
                <p className="settle-pre">{p.agreed_test.protocol}</p>
                <h3>What each result would mean</h3>
                <dl className="settle-claim">{Object.entries(p.agreed_test.outcomes).map(([k, v]) => <div key={k}><dt className="small muted">{meaning(k, p)}</dt><dd>{v}</dd></div>)}</dl>
              </section>
            )}
            {p.result && (
              <section className="card stack">
                <h2>Result</h2>
                <p><strong>{meaning(p.result.outcome, p)}</strong>: {p.result.outcome_means}</p>
                {!!p.runner_known_to?.length && <p className="small muted">The person who ran the test was known to {p.runner_known_to.map((s) => p.claims_and_predictions[s].name).join(" and ")}, who said so before it was agreed.</p>}
                {p.result.observations && <p className="settle-pre">{p.result.observations}</p>}
                {p.result.evidence_url && <p><a href={p.result.evidence_url} target="_blank" rel="noopener noreferrer nofollow">Open the linked data</a></p>}
                {p.result.standing === "contested" && <p className="alert alert-warning">This result is contested by one of the two.</p>}
                {p.responses.map((r, i) => <blockquote key={i}>{r.party === "?" ? "" : `${p.claims_and_predictions[r.party].name}: `}{r.text}</blockquote>)}
              </section>
            )}
            <p className="small muted">{p.note}</p>
            <ReportRecord id={id} />
          </div>
        )}
      </Async>
    </div>
  );
}
