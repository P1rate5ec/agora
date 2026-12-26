"use client";
// Agora's fee as the seller sees it: how it is collected on this deal, and every line across their deals.
import Link from "next/link";
import { escrow, type Deal, type FeeLine } from "@/lib/api/escrow";
import { formatDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { StatusTag } from "@/components/ui";
import { Section } from "./parts";
import { money } from "./words";

export const FEE_STATE: Record<string, string> = {
  due: "Not billed yet", invoiced: "Billed", paid: "Paid", waived: "Not charged", void: "Nothing owed", collected: "Taken at payment", credit: "To be given back", settled: "Given back",
};
/** How the fee is collected, as the end of a sentence. */
export function feeHow(deal: Deal): string {
  if (deal.fee_mode === "application") return "Taken out of the card payment by the payment partner; the fee on anything refunded goes back with it.";
  if (deal.fee_mode === "taken" || deal.rail !== "card" || deal.buyer_group_id) return "Taken from the seller's part.";
  return "Billed to the seller separately.";
}

function Line({ f, step }: { f: FeeLine; step?: string }) {
  return (
    <li className="esc-row"><span className="esc-row-title">{f.deal_title ? <Link href={`/escrow/${encodeURIComponent(f.deal_id)}`}>{f.deal_title}</Link> : step ?? "Fee"}</span>
      <span className="esc-amount">{money(f.amount_minor, f.currency)}</span>
      <span className="small muted">{[f.at ? formatDate(f.at) : "", f.invoice_ref ? `invoice ${f.invoice_ref}` : ""].filter(Boolean).join(" · ")}</span>
      <span className="esc-row-side"><StatusTag status={f.status} label={FEE_STATE[f.status] ?? f.status} /></span></li>
  );
}

export function DealFees({ deal }: { deal: Deal }) {
  if (deal.your_role !== "seller" || !deal.fees?.length) return null;
  const many = (deal.milestones?.length ?? 0) > 1;
  const step = (f: FeeLine) => { const m = deal.milestones?.find((x) => x.id === f.milestone_id); return m && many ? `Step ${m.position + 1}: ${m.description}` : "Fee on this deal"; };
  return (
    <Section title="Agora's fee" glyph="pay" note={feeHow(deal)}>
      <ul className="esc-list" aria-label="Agora's fee">{deal.fees.map((f) => <Line key={f.id} f={f} step={step(f)} />)}</ul>
    </Section>
  );
}

/** On the page of all deals: shown only to people who have sold something by card. */
export function MyFees() {
  const q = useApi(() => escrow.fees().catch(() => ({ totals: [], lines: [] })), []);
  if (!q.data?.lines.length) return null;
  const owed = q.data.totals.filter((t) => t.status === "due" || t.status === "invoiced");
  const by = [...new Set(owed.map((t) => t.currency))].map((c) => money(owed.filter((t) => t.currency === c).reduce((s, t) => s + t.amount_minor, 0), c));
  return (
    <details className="card esc-section">
      <summary><strong>Fees to Agora</strong> <span className="small muted">{by.length ? `${by.join(" and ")} open` : "nothing open"}</span></summary>
      <p className="small muted">Agora keeps a percentage of what you were paid on card deals. Open amounts are billed to you; do not pay before you have an invoice from Agora.</p>
      <ul className="esc-list" aria-label="Fees to Agora">{q.data.lines.map((f) => <Line key={f.id} f={f} />)}</ul>
    </details>
  );
}
