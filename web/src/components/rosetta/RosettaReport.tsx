"use client";
import Link from "next/link";
import { rosetta, type Report, type Verdict } from "@/lib/api/rosetta";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";
import { BridgeCard } from "./BridgeCard";

export function RosettaReport() {
  const state = useApi(() => rosetta.report(), []);
  const action = useAction();
  const apply = (fn: () => Promise<Report>, ok: string) => action.run(async () => state.setData(await fn()), ok);

  const verdict = (key: string, v: Verdict) => action.run(async () => {
    await rosetta.feedback(key, v);
    state.setData((s) => ({ ...s!, items: s!.items.map((i) => (i.key === key ? { ...i, feedback: v } : i)) }));
  }, "Thanks, noted.");

  return (
    <div className="stack">
      <ActionStatus error={action.error} done={action.done} />
      <Async state={state} skeletonCount={3}>
        {(r) => {
          const written = r.report_id !== null;
          const remove = (written || r.sent_queries.length > 0) && <ConfirmButton label={written ? "Delete this report" : "Clear this list"}
            question={written ? "Delete this report and your feedback?" : "Clear the list of sent queries?"} yesLabel="Delete"
            onConfirm={async () => { await apply(rosetta.remove, "Deleted."); }} />;
          if (r.needs_ai_opt_in) {
            return (
              <section className="card stack" aria-labelledby="ro-ai">
                <h2 id="ro-ai">Turn on AI features first</h2>
                <p>This report reads your profile and research with AI. Nothing is read or sent until you allow it.</p>
                <div className="row"><Link href="/settings/feed#ai-h" className="btn btn-primary">Open AI settings</Link>{remove}</div>
              </section>
            );
          }
          if (r.needs_search_consent && !r.search_available && !written) {
            return (
              <section className="card stack" aria-labelledby="ro-off">
                <h2 id="ro-off">Not available yet</h2>
                <p>The literature search is not set up here yet, so no report can be written. Nothing was sent. Please look again later.</p>
              </section>
            );
          }
          return (
            <>
              {r.needs_search_consent && r.search_available && (
                <section className="card stack" aria-labelledby="ro-ok">
                  <h2 id="ro-ok">{written ? "Searches are off" : "Before your first report"}</h2>
                  <p>{r.search_notice}</p>
                  <p className="small muted">You can withdraw this at any time on this page. The queries that were sent are listed under your report.</p>
                  <div>
                    <button type="button" className="btn btn-primary" disabled={action.busy}
                      onClick={() => apply(async () => { await rosetta.consent(true); return rosetta.report(); }, "")}>
                      {action.busy ? "Working…" : written ? "I agree, allow new searches" : "I agree, write my report"}
                    </button>
                  </div>
                </section>
              )}
              {(!r.needs_search_consent || written) && (
                <>
                  {!r.search_available && <p className="notice" role="note">The literature search is not set up here yet, so no new report can be written.</p>}
                  {r.error && <p role="alert" className="alert alert-error">{r.error}</p>}
                  {r.generating && (
                    <p className="notice" role="status">Your report is being written. This takes a minute.{" "}
                      <button type="button" className="btn btn-sm" onClick={state.reload}>Check again</button></p>
                  )}
                  {r.stale && !r.generating && <p className="notice">Your profile changed since this was written.</p>}
                  {r.items.length > 0 ? (
                    <ul className="stack plain" aria-label="Places to look">
                      {r.items.map((it) => <BridgeCard key={it.key} item={it} busy={action.busy} onVerdict={(v) => verdict(it.key, v)} />)}
                    </ul>
                  ) : r.state === "no_matches" ? (
                    <EmptyState k="gap" text="No convincing match this time. A sharper open question on your profile often helps." />
                  ) : !r.generating && (
                    <EmptyState k="gap" text="No report yet. Add an open question or your papers to your profile, then write one." />
                  )}
                  {!r.needs_search_consent && <p className="small muted">{r.notice}{r.generated_at ? ` Written ${formatDay(r.generated_at)}.` : ""}</p>}
                  <div className="row">
                    {!r.needs_search_consent && (
                      <button type="button" className="btn btn-primary" disabled={action.busy || r.generating || !r.search_available || r.runs_left === 0}
                        onClick={() => apply(rosetta.regenerate, "Finished looking.")}>
                        {action.busy ? "Working…" : written ? "Write a new report" : "Write my report"}
                      </button>
                    )}
                    <Link href="/profile/edit" className="btn">Edit my profile</Link>
                    {!r.needs_search_consent && <span className="small muted">{r.runs_left === 0 ? "No new report until tomorrow." : `${r.runs_left} left today.`}</span>}
                  </div>
                  <section className="card stack" aria-labelledby="ro-privacy">
                    <h2 id="ro-privacy" className="gh">What left Agora</h2>
                    {r.sent_queries.length > 0 ? (
                      <details><summary>Search queries sent ({r.sent_queries.length})</summary>
                        <ul>{r.sent_queries.map((q) => <li key={q} style={{ overflowWrap: "anywhere" }}>{q}</li>)}</ul>
                      </details>
                    ) : <p className="small muted">No search query has been sent.</p>}
                    <div className="row">
                      {remove}
                      {!r.needs_search_consent && <ConfirmButton label="Stop sending searches" question="Stop new searches? Your current report stays until you delete it." yesLabel="Stop" danger={false}
                        onConfirm={async () => { await apply(() => rosetta.consent(false), "No more searches will be sent."); }} />}
                    </div>
                  </section>
                </>
              )}
            </>
          );
        }}
      </Async>
    </div>
  );
}
