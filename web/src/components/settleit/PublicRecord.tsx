"use client";
import { settleit } from "@/lib/api/settleit";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";

export function PublicRecord({ id }: { id: string }) {
  const state = useApi(() => settleit.published(id), [id]);
  return (
    <>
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
                <ul>{Object.entries(p.agreed_test.outcomes).map(([k, v]) => <li key={k}>{v}</li>)}</ul>
              </section>
            )}
            {p.result && (
              <section className="card stack">
                <h2>Result</h2>
                <p>{p.result.outcome_means}</p>
                {p.result.observations && <p className="settle-pre">{p.result.observations}</p>}
                {p.result.evidence_url && <p><a href={p.result.evidence_url} target="_blank" rel="noopener noreferrer nofollow">Open the linked data</a></p>}
                {p.result.standing === "contested" && <p className="alert alert-warning">This result is contested by one of the two.</p>}
                {p.responses.map((r, i) => <blockquote key={i}>{r.party === "?" ? "" : `${p.claims_and_predictions[r.party].name}: `}{r.text}</blockquote>)}
              </section>
            )}
            <p className="small muted">{p.note}</p>
          </div>
        )}
      </Async>
    </>
  );
}
