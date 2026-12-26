"use client";
// Staff: a refund the payment partner accepted and could not deliver. The server says what may be done with the money.
import type { ReactNode } from "react";
import { staffQueues, type PaymentWebhook, type RefundChoice } from "@/lib/api/staffQueues";
import { moneyText } from "@/lib/money";
import { timeAgo } from "@/components/ui";
import { Id, StaffAction, StaffRow } from "../staffKit";

export function RefundFailed({ w, onDone }: { w: PaymentWebhook; onDone: () => void }) {
  const amount = w.amount_minor !== null && w.currency ? moneyText(w.amount_minor, w.currency.toUpperCase()) : "the money";
  const choice: Record<RefundChoice, { label: string; title: string; effect: ReactNode; done: string }> = {
    retry: { label: "Send again", title: "Send this refund again?", done: "The refund was asked for again.",
      effect: <p>The partner is told to refund <strong>{amount}</strong> to the card that paid. If that card is closed it will fail again.</p> },
    paid_by_hand: { label: "Returned by hand", title: "Was this money returned another way?", done: "Recorded as returned.",
      effect: <p>Agora sends nothing. Only record this when <strong>{amount}</strong> has reached the person another way.</p> },
    dismiss: { label: "Leave in the wallet", title: "Leave the money in the wallet?", done: "Closed. The money stays in the wallet.",
      effect: <p><strong>{amount}</strong> is back in the wallet it had topped up, and can be spent there. Nothing else happens.</p> },
  };
  return (
    <StaffRow label={`Refund ${w.id}`} title={<><strong>{amount}</strong> · a refund did not arrive</>}
      meta={<>{w.provider} · checkout <Id>{w.checkout_id}</Id> · {timeAgo(w.received_at)}</>}
      actions={(w.choices ?? []).map((k) => (
        <StaffAction key={k} label={choice[k].label} name={`${choice[k].label}: refund ${w.id}`} title={choice[k].title} confirm={choice[k].label} danger={k !== "dismiss"}
          reason reasonLabel="What you checked with the partner" maxReason={500} effect={choice[k].effect}
          run={async (v) => { await staffQueues.resolveWebhook(w.id, k, v.reason!.trim()); return choice[k].done; }} onDone={onDone} />
      ))}>
      <p className="small staff-row-text">The bank of the person who paid did not accept it. They were told that staff will look at it.</p>
    </StaffRow>
  );
}
