"use client";
// What happened, in order, and every movement of the money; both can be kept as a file.
import { escrow, type AuditEntry, type Deal, type Receipt } from "@/lib/api/escrow";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { ErrorState, Skeleton } from "@/components/kit";
import { Go, Section, type Act } from "./parts";
import { cap, changeWords, money, percent, roleWord } from "./words";

const DONE: Record<string, string> = {
  created: "made the draft", proposed: "sent the terms to the other side", signed: "signed the terms", accepted: "Both sides have signed",
  terms_changed: "changed the terms", card_updated: "updated the terms", reopened: "The deal is open for signing again", cancelled: "cancelled the deal",
  arbiter_nominated: "named an arbiter", arbiter_accepted: "accepted the arbiter role", arbiter_declined: "will not act as arbiter", arbiter_overdue: "The arbiter's time to decide ran out",
  arbiter_draw_proposed: "asked Agora to draw three arbiters", arbiter_struck: "struck a drawn name", pubkey_set: "registered a public key", payout_address_set: "set an address",
  seller_account_set: "connected a payout account", funding_vote_proposed: "opened the group vote on paying", funding_started: "started the payment", funding_failed: "The payment did not go through",
  funding_held: "What arrived did not match the deal", funding_reviewed: "checked the payment", funded: "The deal was paid", late_funding_refunded: "A late payment was sent back",
  started: "started the work", delivered: "delivered a step", changes_requested: "asked for changes", review_reminder: "The buyer was reminded to look at a delivery",
  release_approved: "accepted a step", release_signed: "ordered a payment", milestone_released: "A step was paid to the seller", milestone_refunded: "A step went back to the buyer",
  milestone_settled: "A step was settled", refund_reason: "A refund was ordered", spend_prepared: "A Bitcoin payment was prepared", spend_signed: "signed a Bitcoin payment",
  spend_rebuilt: "prepared a Bitcoin payment again", leftover_refund_prepared: "prepared the return of left-over coins", leftover_refunded: "Left-over coins were returned",
  payout_failed: "A payment stopped", payout_retry: "sent a payment again", payout_resumed: "A payment was taken up again", payout_reversed: "The bank returned a payment",
  payout_escalated: "A payment failed several times; staff were told", payout_mismatch: "The partner reported a different amount; staff were told",
  disputed: "opened a dispute", dispute_note: "added to the case", dispute_withdrawn: "took the dispute back", mediator_assigned: "named a mediator", resolution_needs_split: "The mediators decided; staff work out the amounts",
  resolution_applied: "The dispute was decided", settlement_offered: "offered how to divide the money", settlement_withdrawn: "took the offer back", settlement_declined: "declined the offer", settlement_agreed: "accepted the offer",
  refund_failed: "The buyer's bank did not take a refund; staff were told", refund_again: "sent a refund again", refund_by_hand: "recorded that the money was returned another way",
  chargeback_opened: "The buyer's bank opened a review of the card payment", chargeback_closed: "The bank finished its review of the card payment",
  chargeback: "The buyer's bank opened a review of the card payment", referee_recorded: "The referee result was recorded", score_recorded: "A score was recorded",
  title_transferred: "The agreed ownership share passed to the buyer", title_transfer_waiting: "The agreed change of ownership is not recorded yet: record it together in the IP registry",
  settled: "All money is settled", released: "Everything was paid out", refunded: "Everything was refunded", closed: "The deal was closed", party_left: "One side left Agora",
};
/** One history entry as a sentence. Entries that start with a capital have no actor. */
export function sentence(x: AuditEntry): string {
  if (x.action === "disputed" && x.by === "system") return "Agora handed the deal to staff for a decision";
  const said = DONE[x.action] ?? x.action.replace(/_/g, " ");
  if (/^[A-Z]/.test(said)) return said;
  return `${cap(roleWord(x.by, x.yours ? x.by : undefined))} ${said}`;
}
function detail(x: AuditEntry, deal: Deal): string {
  const d = x.data ?? {};
  const step = (deal.milestones ?? []).find((m) => m.id === d.milestone_id);
  const bits = [
    step && (deal.milestones?.length ?? 0) > 1 ? `Step ${step.position + 1}: ${step.description}` : "",
    typeof d.reason === "string" && x.action === "cancelled" ? d.reason : "",
    Array.isArray(d.changes) ? (d.changes as { field: string }[]).map((c) => changeWords(c.field)).join(", ") : "",
    x.action === "chargeback_closed" ? (d.result === "won" ? "the payment stands" : d.result === "lost" ? "the buyer got the money back" : "") : "",
    typeof d.buyer_bps === "number" ? `${percent(d.buyer_bps)} to the buyer, ${percent(10_000 - d.buyer_bps)} to the seller` : "",
  ];
  return bits.filter(Boolean).join(". ");
}

export function History({ deal, act }: { deal: Deal; act: Act }) {
  const q = useApi(() => escrow.audit(deal.id), [deal.id, deal.updated_at, deal.state]);
  return (
    <Section title="History" glyph="transmit">
      {q.error ? <ErrorState message={q.error} onRetry={q.reload} /> : !q.data ? <Skeleton variant="row" count={3} label="Loading history" /> : (
        <ol className="esc-time" aria-label="Events">
          {q.data.map((x, i) => <li key={i}>{sentence(x)}{detail(x, deal) && <span className="small muted">{" "}({detail(x, deal)})</span>}<br /><time className="small muted" dateTime={x.at ?? undefined}>{x.at ? formatAbsolute(x.at) : ""}</time></li>)}
        </ol>
      )}
      <div className="esc-actions"><Go onGo={() => act(async () => save(`agora-deal-${deal.id}.json`, JSON.stringify(await escrow.evidencePack(deal.id), null, 2)))}>Download the record</Go></div>
      <p className="small muted flush">The record holds the terms, signatures, deliveries and dates: what a card company asks for when a payment is questioned.</p>
    </Section>
  );
}
function save(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

const KIND: Record<string, string> = { funding: "Paid by the buyer", release: "Paid to the seller", refund: "Back to the buyer" };
const STATUS: Record<string, string> = { paid: "done", confirmed: "done", broadcast: "sent, waiting for the network", pending: "on its way", sent: "on its way", failed: "failed", returned: "returned by the bank", retried: "failed, sent again" };
export function Receipts({ deal }: { deal: Deal }) {
  const has = !["draft", "proposed", "accepted"].includes(deal.state);
  const q = useApi(async () => (has ? escrow.receipts(deal.id) : []), [deal.id, deal.updated_at, deal.state]);
  if (!has || (q.data && !q.data.length)) return null;
  return (
    <Section title="Money movements" glyph="pay">
      {q.error ? <ErrorState message={q.error} onRetry={q.reload} /> : !q.data ? <Skeleton variant="row" count={2} label="Loading receipts" /> : (
        <ul className="esc-list" aria-label="Money movements">{q.data.map((r, i) => <Line key={i} r={r} deal={deal} />)}</ul>)}
    </Section>
  );
}
function Line({ r, deal }: { r: Receipt; deal: Deal }) {
  const step = (deal.milestones ?? []).find((m) => m.id === r.milestone_id);
  const unsigned = deal.rail === "crypto" && r.status === "pending";
  return (
    <li className="esc-row"><span className="esc-row-title">{KIND[r.kind] ?? r.kind}</span><span className="esc-amount">{money(r.amount_minor, r.currency)}</span>
      <span className="small muted">{[step && (deal.milestones?.length ?? 0) > 1 ? `Step ${step.position + 1}` : "", unsigned ? "waiting for signatures" : STATUS[r.status] ?? r.status, r.at ? formatAbsolute(r.at) : "",
        r.fee_minor ? `Agora fee ${money(r.fee_minor, r.currency)}${r.fee_invoiced ? " billed separately" : " taken off"}` : "", r.network_fee_minor ? `network fee ${money(r.network_fee_minor, "BTC")}` : ""].filter(Boolean).join(" · ")}
        {r.ref && deal.rail === "crypto" && <><br /><code className="esc-break">{r.ref}</code></>}</span></li>
  );
}
