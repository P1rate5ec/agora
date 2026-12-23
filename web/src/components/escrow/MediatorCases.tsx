"use client";
// A member staff named as mediator: the disputes waiting for their decision. Hidden for everyone who has none.
import { escrow } from "@/lib/api/escrow";
import type { EscrowDisputeDetail } from "@/lib/api/staffEscrow";
import { useApi } from "@/lib/useApi";
import { SplitAction } from "@/components/staff/EscrowStaff";
import { words } from "@/components/staff/staffKit";
import { money } from "./DealCard";

export function MediatorCases() {
  const q = useApi<EscrowDisputeDetail[]>(() => escrow.mediatorCases());
  if (!q.data?.length) return null;
  return (
    <section className="card stack" aria-labelledby="esc-med-h">
      <h2 id="esc-med-h" className="gh">Disputes for you to decide</h2>
      <p className="small muted flush">Agora staff asked you to decide these. Read both sides, then divide the money once.</p>
      <ul className="plain staff-rows">
        {q.data.map((d) => (
          <li key={d.dispute_id} className="staff-row">
            <div className="staff-row-main">
              <p className="staff-row-title"><strong>{d.title}</strong>, {money(d.undecided_minor, d.currency)} to decide</p>
              {d.statement && <blockquote className="small staff-row-text">{d.statement}</blockquote>}
              <ul className="small" aria-label="Steps of the deal">{d.milestones.map((m) => <li key={m.position}>{money(m.amount_minor, d.currency)} · {words(m.state)}{m.description && ` · ${m.description}`}</li>)}</ul>
            </div>
            <div className="row staff-row-acts"><SplitAction x={d} onDone={q.reload} /></div>
          </li>
        ))}
      </ul>
    </section>
  );
}
