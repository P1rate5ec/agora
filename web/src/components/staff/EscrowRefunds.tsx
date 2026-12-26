"use client";
// Staff: a buyer's payment that had to go back (it came late, or did not fit the deal) and that the bank did not take.
import { staffEscrow, type EscrowQueue, type FailedRefund } from "@/lib/api/staffEscrow";
import { money } from "@/components/escrow/words";
import { timeAgo } from "@/components/ui";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, type useStaffList } from "./staffKit";

export function FailedRefunds({ q }: { q: ReturnType<typeof useStaffList<EscrowQueue>> }) {
  return (
    <StaffPanel title="Refunds that did not arrive" state={q} isEmpty={(d) => !d.refunds?.length} empty="Every refund arrived."
      note="The money is with the payment partner and belongs to the buyer. Look there first: a closed card needs another way back.">
      {(d) => <StaffRows label="Refunds that did not arrive">{d.refunds!.map((x) => <Row key={x.refund_id} x={x} onDone={q.reload} />)}</StaffRows>}
    </StaffPanel>
  );
}

function Row({ x, onDone }: { x: FailedRefund; onDone: () => void }) {
  const amount = money(x.amount_minor, x.currency), buyer = x.buyer_id ? x.people?.[x.buyer_id]?.name ?? "the buyer" : "the buyer";
  return (
    <StaffRow label={`Refund ${x.refund_id}`} title={<><strong>{amount}</strong> back to {buyer}</>} tags={x.you_are_part && <span className="tag tag-accent">you are part of this deal</span>}
      meta={<>deal <Id>{x.deal_id}</Id> · tried {x.attempt === 1 ? "once" : `${x.attempt} times`}{x.since && <> · {timeAgo(x.since)}</>}</>}
      actions={!x.you_are_part && <>
        <StaffAction label="Send again" name={`Send again: refund of deal ${x.deal_id}`} title="Send this refund again?" confirm="Send again" danger reason maxReason={500}
          effect={<p>The partner is told to refund <strong>{amount}</strong> to the card that paid. Nobody can change where it goes.</p>}
          run={async (v) => { await staffEscrow.settleRefund(x.refund_id, "again", v.reason!.trim()); return "Sent again."; }} onDone={onDone} />
        <StaffAction label="Returned by hand" name={`Returned by hand: refund of deal ${x.deal_id}`} title="Was this money returned another way?" confirm="Record it" danger reason reasonLabel="How and when it was returned" maxReason={500}
          effect={<p>Agora sends nothing. Only record this when <strong>{amount}</strong> has reached the buyer another way.</p>}
          run={async (v) => { await staffEscrow.settleRefund(x.refund_id, "by_hand", v.reason!.trim()); return "Recorded."; }} onDone={onDone} />
      </>} />
  );
}
