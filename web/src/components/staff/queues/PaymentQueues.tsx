"use client";
// Staff work on payments: messages Agora could not book, requests to the shared pool, and the ledger check. Admins only.
import { useState } from "react";
import { staffQueues, type LedgerCheck, type PaymentWebhook } from "@/lib/api/staffQueues";
import { moneyText } from "@/lib/money";
import { timeAgo } from "@/components/ui";
import { SegmentedControl } from "@/components/kit";
import { RefundFailed } from "./RefundFailed";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

export function PaymentQueues() {
  return <div className="stack"><Messages /><PoolRequests /><Ledger /></div>;
}

/** Why a message is held, in plain words; anything unknown keeps its code. */
const WHY: Record<string, string> = {
  amount_mismatch: "What arrived is not the amount that was asked for.", currency_mismatch: "The money arrived in another currency.",
  partially_paid: "Only part of the amount arrived.", invalid_after_paid: "The partner first said paid, then took it back.",
  disputed: "The payer's bank opened a dispute.", refunded_at_provider: "The partner had already refunded it.", refund_state_unknown: "The partner did not say how much was refunded.",
};

function Messages() {
  const [show, setShow] = useState<"dead" | "held">("dead");
  const q = useStaffList(() => staffQueues.webhooks(show), [show]);
  return (
    <StaffPanel title="Payment messages" role="admin" state={q} isEmpty={(d) => d.length === 0} empty={show === "dead" ? "No payment message failed." : "No payment message is held."}
      note="Messages from the payment partner that Agora could not book. Fix the cause first, then try again."
      filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)} options={[{ value: "dead", label: "Failed" }, { value: "held", label: "Held" }]} />}>
      {(d) => <StaffRows label="Payment messages">{d.map((w) => w.choices ? <RefundFailed key={w.id} w={w} onDone={q.reload} /> : <Message key={w.id} w={w} onDone={q.reload} />)}</StaffRows>}
    </StaffPanel>
  );
}

function Message({ w, onDone }: { w: PaymentWebhook; onDone: () => void }) {
  const amount = w.amount_minor !== null && w.currency ? moneyText(w.amount_minor, w.currency.toUpperCase()) : "no amount";
  const canCredit = w.kind === "paid" && w.last_error === "amount_mismatch" && (w.amount_minor ?? 0) > 0;
  return (
    <StaffRow label={`Message ${w.id}`} title={<><strong>{amount}</strong> · {words(w.raw_type || w.kind)}</>} meta={<>{w.provider} · checkout <Id>{w.checkout_id}</Id> · {timeAgo(w.received_at)} · {w.attempts} {w.attempts === 1 ? "try" : "tries"}</>}
      actions={<>
        <StaffAction label="Try again" name={`Try again: message ${w.id}`} title="Book this payment message again?" confirm="Try again" danger
          effect={<p>Agora reads this message again. If it now matches a payment, <strong>{amount}</strong> is booked to the wallet it belongs to. The same payment is never booked twice.</p>}
          run={async () => { const r = await staffQueues.retryWebhook(w.id); return r.status === "processed" ? "Booked." : `Tried again: it is now ${words(r.status)}.`; }} onDone={onDone} />
        {canCredit && <StaffAction label="Book what arrived" name={`Book what arrived: message ${w.id}`} title={`Book ${amount}?`} confirm="Book it" danger reason reasonLabel="How you checked it" maxReason={500}
          effect={<p><strong>{amount}</strong>, the amount the partner reported, goes into the wallet. Check the partner&apos;s own dashboard first: this cannot be undone here.</p>}
          run={async (v) => { await staffQueues.resolveWebhook(w.id, "credit_reported", v.reason!.trim()); return `${amount} is in the wallet.`; }} onDone={onDone} />}
        <StaffAction label="Dismiss" name={`Dismiss: message ${w.id}`} title="Close this message without booking it?" confirm="Dismiss" danger reason reasonLabel="Why nothing should be booked" maxReason={500}
          effect={<p>No money moves on Agora. If the person did pay, refund them at the payment partner first.</p>}
          run={async (v) => { await staffQueues.resolveWebhook(w.id, "dismiss", v.reason!.trim()); return "Closed. Nothing was booked."; }} onDone={onDone} />
      </>}>
      {w.last_error && <p className="small staff-row-text">{WHY[w.last_error] ?? w.last_error}</p>}
    </StaffRow>
  );
}

function PoolRequests() {
  const q = useStaffList(staffQueues.poolRequests);
  return (
    <StaffPanel title="Requests to the shared pool" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No group is asking the pool for help."
      note="The pool holds other members' gifts. Decide only for groups you are not in.">
      {(d) => (
        <StaffRows label="Requests to the shared pool">
          {d.map((r) => {
            const cur = r.currency ?? "USD", amount = moneyText(r.amount_minor, cur), short = r.pool_balance_minor < r.amount_minor;
            return (
              <StaffRow key={r.contribution_id} label={`${r.group_name}: ${amount}`} title={<><strong>{amount}</strong> · {r.group_name}</>}
                meta={<>{r.plan_name ?? "Split plan"}, {r.period} · share of <Id>{r.user_id}</Id> · asked by <Id>{r.requested_by}</Id>{r.requested_at ? ` · ${timeAgo(r.requested_at)}` : ""}</>}
                actions={<>
                  <StaffAction label="Pay it" name={`Pay ${amount} for ${r.group_name}`} title={`Pay ${amount} from the pool?`} confirm="Pay it" primary disabled={short}
                    effect={<p><strong>{amount}</strong> moves from the shared pool to the wallet of {r.group_name}, and the share counts as paid. The admin who asked is told.</p>}
                    run={async () => { await staffQueues.decidePool(r.contribution_id, true, ""); return "Paid from the pool."; }} onDone={q.reload} />
                  <StaffAction label="Decline" name={`Decline ${r.group_name}`} title="Decline this request?" confirm="Decline" danger reason maxReason={500}
                    effect={<p>The share stays open. The admin who asked is told no, without the reason you write here.</p>}
                    run={async (v) => { await staffQueues.decidePool(r.contribution_id, false, v.reason!.trim()); return "Declined."; }} onDone={q.reload} />
                </>}>
                <p className="small staff-row-text">The pool holds {moneyText(r.pool_balance_minor, cur)}{short ? ": not enough for this share." : "."}</p>
              </StaffRow>
            );
          })}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

const PROBLEMS: Record<string, string> = { unbalanced_transactions: "Postings that do not add up to zero", stray_entries: "Entries that belong to no posting or wallet", checkouts_off: "Top-ups whose amounts differ from the ledger" };
const NOTES: Record<string, string> = { below_zero: "Wallets below zero", deleted_account_with_money: "Deleted accounts with money left", archived_group_with_money: "Archived groups with money left" };

function Ledger() {
  const q = useStaffList<LedgerCheck>(staffQueues.ledgerCheck);
  return (
    <StaffPanel title="Ledger check" role="admin" state={q} note="Adds up every posting and compares every top-up with the ledger. It changes nothing, and also runs once a day.">
      {(d) => {
        const bad = Object.entries(d.problems).filter(([, x]) => x.length), notes = Object.entries(d.notes).filter(([, x]) => x.length);
        return (
          <div className="stack">
            <p className={d.ok ? "flush" : "alert alert-error"} role={d.ok ? "status" : "alert"}>{d.ok ? "Everything adds up." : "The ledger does not add up. Pause payments and call an engineer before anything else moves."}</p>
            {bad.map(([k, x]) => <p key={k} className="small flush">{PROBLEMS[k] ?? words(k)}: {x.map((i) => <span key={i}><Id>{i}</Id> </span>)}</p>)}
            {notes.map(([k, x]) => <div key={k}><p className="small flush"><strong>{NOTES[k] ?? words(k)}</strong></p><ul className="small">{x.map((w) => <li key={w.wallet_id}>{moneyText(w.balance_minor, w.currency)} in <Id>{w.wallet_id}</Id></li>)}</ul></div>)}
          </div>
        );
      }}
    </StaffPanel>
  );
}
