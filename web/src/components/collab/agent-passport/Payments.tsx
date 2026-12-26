"use client";
import { money, passport, type MyAgent, type Spend } from "@/lib/api/passport";
import { formatDate } from "@/lib/format";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Problem, useAction } from "./parts";
import { usePages } from "./usePages";

function status(s: Spend): string {
  if (s.released) return "Given back";
  if (s.counts_today) return "Counts today and this month";
  return s.counts_this_month ? "Counts this month" : "No longer counts";
}

/** Payments the agent agreed to, and the way to give an amount back when a deal never happened. */
export function Payments({ agent, onChanged }: { agent: MyAgent; onChanged: () => void }) {
  const list = usePages((offset) => passport.spends(agent.agent_id, offset), agent.agent_id);
  const act = useAction();
  async function giveBack(s: Spend) {
    if (await act.run(() => passport.release(agent.agent_id, s.id))) { list.reload(); onChanged(); }
  }
  return (
    <div className="stack">
      <p className="small muted">Every payment this agent agreed to. An amount counts against the limits on its own day and month.</p>
      <Problem text={act.error ?? list.error} />
      <Async state={list.first} skeleton="row">
        {() => !list.rows.length ? <EmptyState compact k="pay" text="No payments yet." /> : (
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label={`Payments by ${agent.name}`}>
            {list.rows.map((s) => (
              <li key={s.id} className="spread" style={{ borderTop: "1px solid var(--line-1)", paddingTop: 12 }}>
                <div>
                  <strong>{money(s.amount_minor, s.currency)}</strong>{s.to_name ? ` to ${s.to_name}` : ""}
                  <p className="small muted">{s.purpose_label} · {formatDate(s.at)} · {s.approved_by_you ? "approved by you" : "inside the allowance"} · {status(s)}</p>
                </div>
                {s.counts_this_month && (
                  <ConfirmButton label="Give back" danger={false} yesLabel="Give it back"
                    question="Only do this if the deal did not happen. The amount can then be spent again. The deal itself is not cancelled." onConfirm={() => giveBack(s)} />
                )}
              </li>
            ))}
          </ul>
        )}
      </Async>
      {list.more && <div><button type="button" className="btn btn-sm" disabled={list.busy} onClick={list.loadMore}>{list.busy ? "Loading…" : "Show older"}</button></div>}
    </div>
  );
}
