"use client";
import Link from "next/link";
import { payments, type Topup, type TopupState } from "@/lib/api/payments";
import { moneyText } from "@/lib/money";
import { formatAbsolute, formatDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, toast } from "@/components/kit";
import { Problem, useAction, useOpenCheckout } from "./bits";
import { METHOD_LABEL } from "./TopUpSheet";
import s from "./payments.module.css";

export const STATE_LABEL: Record<TopupState, string> = {
  waiting: "Waiting for payment", paid: "Paid", not_completed: "Not completed", refunded: "Refunded", partly_refunded: "Partly refunded",
  disputed: "Disputed", under_review: "Being checked",
};
/** One plain sentence on where the money is. */
export function stateText(t: Topup): string {
  switch (t.state) {
    case "waiting": return "Nothing has arrived yet. If you did not pay, nothing was charged.";
    case "paid": return "The money is in the wallet.";
    case "not_completed": return "This payment was never finished. Nothing was charged.";
    case "refunded": return `${moneyText(t.refunded_minor, t.currency)} went back to the person who paid.`;
    case "partly_refunded": return `${moneyText(t.refunded_minor, t.currency)} of it went back to the person who paid.`;
    case "disputed": return `The payer's bank took ${moneyText(t.disputed_minor, t.currency)} back while it looks at a dispute.`;
    default: return "What arrived does not match what was asked for. Agora staff are checking it; no money is lost.";
  }
}

export function TopUps({ walletId, emptyTitle = "No top-ups yet", empty = "Top-ups will be listed here, with their state.", onChange }: { walletId: string; emptyTitle?: string; empty?: string; onChange?: () => void }) {
  const list = useApi(() => payments.topups(walletId), [walletId]);
  const again = () => { list.reload(); onChange?.(); };
  return (
    <section className="stack" aria-label="Top-ups">
      <Async state={list} skeleton="row" skeletonCount={2} empty={(d) => d.length === 0} emptyState={<EmptyState compact glyph="deposit" title={emptyTitle} text={empty} />}>
        {(rows) => <ul className={s.rows} aria-label="Top-ups, newest first">{rows.map((t) => <Row key={t.checkout_id} t={t} onChange={again} />)}</ul>}
      </Async>
      <p className="small muted">Want money back? <Link href="/contact">Write to support</Link> and choose &ldquo;Payments and billing&rdquo;. Refunds go back to the card or wallet that paid.</p>
    </section>
  );
}

function Row({ t, onChange }: { t: Topup; onChange: () => void }) {
  const { busy, err, run } = useAction();
  const go = useOpenCheckout();
  const amount = moneyText(t.amount_minor, t.currency);
  return (
    <li className={s.row}>
      <div className={s.what}>
        <p>{t.contribution_id ? "Share of a split plan" : "Top-up"} <StatusTag status={t.state} label={STATE_LABEL[t.state]} /></p>
        <p className={s.meta}>{t.mine ? "By you" : "By a member"} · {METHOD_LABEL[t.method]} · <time dateTime={t.created_at} title={formatAbsolute(t.created_at)}>{formatDate(t.created_at)}</time></p>
        <p className={s.meta}>{stateText(t)}</p>
      </div>
      <div className={s.money}><p className={s.num}>{amount}</p></div>
      {t.mine && t.state === "waiting" && (
        <div className={s.rowActs}>
          {t.url && <button type="button" className="btn btn-sm btn-primary" disabled={busy} aria-label={`Continue the payment of ${amount}`} onClick={() => run(async () => go(t.url!))}>Continue</button>}
          <button type="button" className="btn btn-sm" disabled={busy} aria-label={`Check the payment of ${amount} now`} onClick={() => run(async () => {
            const c = await payments.checkCheckout(t.checkout_id);
            toast(c.state === "waiting" ? "The payment partner has not received it yet." : STATE_LABEL[c.state]);
            onChange();
          })}>Check now</button>
          <ConfirmButton label="Stop this payment" danger={false} disabled={busy} yesLabel="Yes, stop it" question={`Close the payment page for ${amount}?`}
            onConfirm={() => run(async () => { await payments.cancelCheckout(t.checkout_id); toast("Stopped. Nothing was charged."); onChange(); })} />
        </div>
      )}
      {err && <div className={s.rowActs}><Problem text={err} /></div>}
    </li>
  );
}
