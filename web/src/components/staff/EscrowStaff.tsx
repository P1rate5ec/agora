"use client";
// Staff: escrow decisions. Fundings the payment partner reported differently from the deal, disputes (name a mediator,
// or divide the money), and payouts that stopped. Agora never holds the money: a decision tells the partner what to do.
// Staff who are part of a deal see it marked and get no buttons; the server refuses them as well.
import { useState } from "react";
import type { DealPerson } from "@/lib/api/escrow";
import { staffEscrow, type EscrowDisputeRow, type HeldFunding, type StoppedPayout } from "@/lib/api/staffEscrow";
import { ApiError } from "@/lib/api/http";
import { PersonPicker, type Picked } from "@/components/escrow/PersonPicker";
import { CaseText } from "@/components/escrow/CaseText";
import { bpsOf, money, percent } from "@/components/escrow/words";
import { formatAbsolute } from "@/lib/format";
import { timeAgo } from "@/components/ui";
import { FailedRefunds } from "./EscrowRefunds";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "./staffKit";

export function EscrowStaff() {
  const q = useStaffList(staffEscrow.queue);
  return (
    <div className="stack">
      <StaffPanel title="Payments held for a check" state={q} isEmpty={(d) => d.held.length === 0} empty="No payment is held."
        note="The payment partner received something other than the deal says. Check it with the partner before you decide.">
        {(d) => <StaffRows label="Payments held for a check">{d.held.map((x) => <Held key={x.deal_id} x={x} onDone={q.reload} />)}</StaffRows>}
      </StaffPanel>
      <StaffPanel title="Disputes" state={q} isEmpty={(d) => d.disputes.length === 0} empty="No deal is in dispute.">
        {(d) => <StaffRows label="Disputes">{d.disputes.map((x) => <Dispute key={x.dispute_id} x={x} onDone={q.reload} />)}</StaffRows>}
      </StaffPanel>
      <StaffPanel title="Payouts that stopped" state={q} isEmpty={(d) => d.payouts.length === 0} empty="Every payout is on its way."
        note="The partner refused or returned these, or they failed too often. Fix the cause with the partner first.">
        {(d) => <StaffRows label="Payouts that stopped">{d.payouts.map((x) => <Payout key={x.milestone_id} x={x} onDone={q.reload} />)}</StaffRows>}
      </StaffPanel>
      <FailedRefunds q={q} />
    </div>
  );
}

type Named = { buyer_id: string | null; seller_id: string; people?: Record<string, DealPerson> };
/** A name with the id beside it; a deal of a buying group names the group as well. */
const Who = ({ x, id }: { x: Named; id: string | null }) => <>{id && x.people?.[id]?.name ? <>{x.people[id].name} </> : null}<Id>{id}</Id></>;
const People = ({ x }: { x: Named }) => <>buyer {x.buyer_id ? <Who x={x} id={x.buyer_id} /> : "a group"} · seller <Who x={x} id={x.seller_id} /></>;
const PART = <span className="tag tag-accent">you are part of this deal</span>;

function Held({ x, onDone }: { x: HeldFunding; onDone: () => void }) {
  const got = x.received_minor === null ? "an unknown amount" : money(x.received_minor, x.received_currency ?? x.currency);
  const total = money(x.total_minor, x.currency);
  return (
    <StaffRow label={`Deal ${x.deal_id}`} title={<>Received <strong>{got}</strong>, the deal says <strong>{total}</strong></>} tags={x.you_are_part && PART}
      meta={<>deal <Id>{x.deal_id}</Id> · <People x={x} />{x.held_at && <> · held {timeAgo(x.held_at)}</>}</>}
      actions={!x.you_are_part && <>
        <StaffAction label="Send back" name={`Send back the payment for deal ${x.deal_id}`} title="Send this payment back?" confirm="Send it back" danger reason
          effect={<><p>{x.received_minor === null
            ? "The partner did not say how much arrived, so Agora cannot order a refund: refund the buyer at the partner by hand."
            : <>The partner is told to refund <strong>{got}</strong> to the buyer.</>}</p><p>The deal goes back to &quot;accepted&quot; and the buyer can pay again. A refund cannot be taken back.</p></>}
          run={async (v) => { await staffEscrow.reviewFunding(x.deal_id, false, v.reason!); return x.received_minor === null ? "Sent back to accepted. Refund the buyer at the partner." : "The refund was ordered and the buyer can pay again."; }} onDone={onDone} />
        <StaffAction label="Accept" name={`Accept the payment for deal ${x.deal_id}`} title="Accept this payment as the full amount?" confirm="Accept as paid" danger reason
          effect={<p>The deal counts as fully paid (<strong>{total}</strong>) although the partner reported <strong>{got}</strong>. Work starts, and the seller is later paid from the full {total}. Only accept when the partner confirms the money is there.</p>}
          run={async (v) => { await staffEscrow.reviewFunding(x.deal_id, true, v.reason!); return "Accepted. The deal is funded."; }} onDone={onDone} />
      </>}>
      <ul className="small" aria-label="What does not match">{x.problems.map((p) => <li key={p}>{p}</li>)}</ul>
    </StaffRow>
  );
}

const VIA = { arbiter: "The arbiter both sides named decides this one.", local: "Escrow staff or a mediator decide this one.", governance: "The mediators of group governance handle this one." } as const;

function Dispute({ x, onDone }: { x: EscrowDisputeRow; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const waits = x.via === "governance" && !x.needs_split;
  return (
    <StaffRow label={`Dispute ${x.dispute_id}`} title={<>{money(x.undecided_minor, x.currency)} to decide, of {money(x.total_minor, x.currency)}</>}
      tags={<>{x.needs_split && <span className="tag tag-accent">needs a split</span>}{x.you_are_part && PART}</>}
      meta={<>deal <Id>{x.deal_id}</Id> · <People x={x} />{x.opened_at && <> · opened {timeAgo(x.opened_at)}</>}</>}
      actions={!x.you_are_part && <>
        <button type="button" className="btn btn-sm btn-ghost" aria-expanded={open} aria-label={`${open ? "Hide case" : "Show case"} of deal ${x.deal_id}`} onClick={() => setOpen(!open)}>{open ? "Hide case" : "Show case"}</button>
        {x.local && x.via !== "arbiter" && <NameMediator x={x} onDone={onDone} />}
        {!x.arbiter_waits && <SplitAction x={x} onDone={onDone} />}
      </>}>
      <p className="small flush">{VIA[x.via] ?? VIA.governance}{x.mediator_id && x.via !== "arbiter" && <> Mediator: <Id>{x.mediator_id}</Id>.</>}
        {x.arbiter_waits && ` Staff can step in only if the arbiter has not decided by ${x.decide_by ? formatAbsolute(x.decide_by) : "their deadline"}.`}
        {waits && " They have not finished: divide the money yourself only when they cannot."}</p>
      {open && <Case id={x.dispute_id} />}
    </StaffRow>
  );
}

export { bpsOf };

export function SplitAction({ x, onDone }: { x: EscrowDisputeRow; onDone: () => void }) {
  return (
    <StaffAction label="Divide the money" name={`Divide the money of deal ${x.deal_id}`} title="Divide the money?" confirm="Decide and pay out" danger reason
      fields={[{ name: "buyer", label: "Share that goes back to the buyer, in %", type: "number", min: 0, max: 100, required: true, maxLength: 6, hint: "The rest goes to the seller. Up to two decimals." }]}
      effect={(v) => {
        const b = bpsOf(v.buyer ?? "");
        const back = b === null ? null : Math.floor((x.undecided_minor * b) / 10_000);
        return (
          <>
            {back === null ? <p>Enter the buyer&apos;s share to see the amounts.</p>
              : <p aria-live="polite">About <strong>{money(back, x.currency)}</strong> goes back to the buyer and <strong>{money(x.undecided_minor - back, x.currency)}</strong> to the seller, less Agora&apos;s {percent(x.fee_bps)} fee on the seller&apos;s part.</p>}
            {x.via === "arbiter" && <p><strong>This overrules the arbiter both sides chose.</strong> Do it only when the arbiter cannot decide.</p>}
            {x.via === "governance" && !x.needs_split && <p><strong>The governance mediators have not finished.</strong></p>}
            <p>{x.rail === "card" ? "The partner is told to pay at once." : "The signers must still sign the payment."} This is final: the decision cannot be changed here.</p>
          </>
        );
      }}
      run={async (v) => {
        const b = bpsOf(v.buyer!);
        if (b === null) throw new Error("not a percentage");
        const split = { buyer_bps: b, seller_bps: 10_000 - b, reason: v.reason! };
        await (x.local ? staffEscrow.resolve(x.dispute_id, split) : staffEscrow.applySplit(x.dispute_id, split));
        return "Decided. The money is on its way.";
      }} onDone={onDone} />
  );
}

function NameMediator({ x, onDone }: { x: EscrowDisputeRow; onDone: () => void }) {
  const [who, setWho] = useState<Picked | null>(null);
  const word = x.mediator_id ? "Change mediator" : "Name mediator";
  return (
    <StaffAction label={word} name={`${word} of deal ${x.deal_id}`} title={x.mediator_id ? "Change the mediator?" : "Name a mediator?"} confirm="Name them" reason
      effect={<><p>This member is told, reads the case, and decides how the money is divided, once and finally.{x.mediator_id && <> They replace <Id>{x.mediator_id}</Id>.</>} Pick someone with no tie to either side; the server refuses a tie it can see.</p>
        <PersonPicker label="Mediator" value={who} onChange={setWho} exclude={[x.buyer_id, x.seller_id, x.mediator_id]} required /></>}
      run={async (v) => {
        if (!who) throw new ApiError(400, "Choose the mediator first.");
        await staffEscrow.assignMediator(x.dispute_id, who.id, v.reason!);
        setWho(null);
        return "The mediator is named.";
      }} onDone={onDone} />
  );
}

function Case({ id }: { id: string }) {
  const q = useStaffList(() => staffEscrow.dispute(id), [id]);
  if (q.error || q.refusal || q.off) return <p role="alert" className="small flush">Could not open the case. <button type="button" className="btn btn-sm btn-ghost" onClick={q.reload}>Try again</button></p>;
  if (!q.data) return <p className="small muted flush" role="status">Loading the case…</p>;
  const d = q.data;
  return (
    <div className="stack" role="group" aria-label={`Case ${d.title}`}>
      <p className="small flush"><strong>{d.title}</strong></p>
      <CaseText d={d} />
      <p className="small muted flush">Opening a case is written to the staff log.</p>
    </div>
  );
}

function Payout({ x, onDone }: { x: StoppedPayout; onDone: () => void }) {
  return (
    <StaffRow label={`Payout ${x.milestone_id}`} title={<>{money(x.amount_minor, x.currency)}, step {x.position + 1}</>}
      tags={<>{x.escalated && <span className="tag tag-accent">failed too often</span>}{x.you_are_part && PART}</>}
      meta={<>deal <Id>{x.deal_id}</Id> · <People x={x} />{x.since && <> · stopped {timeAgo(x.since)}</>}</>}
      actions={!x.you_are_part && (
        <StaffAction label="Send again" name={`Send again: payout of deal ${x.deal_id}`} title="Send this payout again?" confirm="Send again" danger reason
          effect={<><p>The partner is asked again to make {x.moves.length === 1 ? "this payment" : "these payments"}:</p>
            <ul>{x.moves.map((m, i) => <li key={i}><strong>{money(m.amount_minor, x.currency)}</strong> {m.op === "refund" ? "back to the buyer" : "to the seller"} ({words(m.status)})</li>)}</ul>
            <p>It goes only where it was going before; nobody can change the destination here. If it did arrive after all, check with the partner first.</p></>}
          run={async (v) => { await staffEscrow.retryPayout(x.deal_id, x.milestone_id, v.reason!); return "Sent again."; }} onDone={onDone} />
      )} />
  );
}
