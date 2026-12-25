"use client";
import { folklore, type ReviewAsk, type Vote } from "@/lib/api/folklore";
import type { ApiState } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";
import { scopeLabel } from "./labels";

const VOTES: { vote: Vote; label: string }[] = [
  { vote: "confirm", label: "This is true" }, { vote: "dispute", label: "This is not true" }, { vote: "abstain", label: "I cannot say" },
];

export function ReviewInbox({ state }: { state: ApiState<ReviewAsk[] | null> }) {
  const action = useAction();
  const vote = (r: ReviewAsk, v: Vote) => action.run(async () => {
    await folklore.vote(r.review_id, v);
    state.setData((d) => (d ?? []).filter((x) => x.review_id !== r.review_id));
  }, "Recorded. Nobody sees how you answered.");
  return (
    <div className="stack">
      <p className="small muted">You are asked because your verified work covers the subject. You do not see who wrote a statement or how others answered, and nobody sees your answer.</p>
      <ActionStatus error={action.error} done={action.done} />
      <Async state={state}>
        {(rows) => !rows || rows.length === 0 ? <EmptyState k="answer" text="Nothing is waiting for you." /> : (
          <ul className="stack plain" aria-label="Statements to check">
            {rows.map((r) => (
              <li key={r.review_id} className="card stack">
                <span className="small muted">{scopeLabel(r.scope)}</span>
                <p id={`fo-r-${r.review_id}`} style={{ margin: 0, overflowWrap: "anywhere" }}>{r.text}</p>
                {r.reconfirm && <p className="small" style={{ margin: 0 }}>You answered this a while ago. Is it still true?</p>}
                <div className="row" role="group" aria-labelledby={`fo-r-${r.review_id}`}>
                  {VOTES.map((v) => <button key={v.vote} type="button" className="btn btn-sm" disabled={action.busy} onClick={() => vote(r, v.vote)}>{v.label}</button>)}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </div>
  );
}
