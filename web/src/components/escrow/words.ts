// Words and sums of the deal screens: amounts, states, and the one sentence that says what happens next.
import type { Deal, Milestone } from "@/lib/api/escrow";
import { SATS_PER_BTC } from "@/lib/api/escrow";
import { formatAbsolute } from "@/lib/format";

export const PRE_FUNDING = ["draft", "proposed", "accepted"];
export const PAID_STATES = ["funded", "in_progress", "disputed"];
export const SETTLED = ["released", "refunded", "split"];

/** Satoshis as BTC, all eight decimals: a Bitcoin amount is never rounded. */
export function btc(sats: number): string {
  return `${(sats / SATS_PER_BTC).toFixed(8)} BTC`;
}
export function money(minor: number, currency: string): string {
  if (currency === "BTC") return btc(minor);
  return new Intl.NumberFormat("en-CA", { style: "currency", currency }).format(minor / 100);
}
/** What someone typed ("1,200.50", "0.001") as minor units; null when it is not an amount of this currency. */
export function toMinor(text: string, currency: string): number | null {
  const places = currency === "BTC" ? 8 : 2;
  let t = text.trim().replace(/\s/g, "");
  if (/^\d{1,3}(,\d{3})+(\.\d*)?$/.test(t)) t = t.replace(/,/g, "");
  t = t.replace(",", ".");
  if (!/^\d{1,12}(\.\d*)?$/.test(t)) return null;
  const [whole = "0", part = ""] = t.split(".");
  if (part.length > places) return null;
  const minor = Number(whole + part.padEnd(places, "0"));
  return Number.isSafeInteger(minor) && minor > 0 ? minor : null;
}
/** Minor units as plain text for an input: 120050 -> "1200.50". */
export function minorText(minor: number, currency: string): string {
  return currency === "BTC" ? (minor / SATS_PER_BTC).toFixed(8).replace(/0+$/, "").replace(/\.$/, "") : (minor / 100).toFixed(2);
}
/** Agora's fee on an amount, half up, like the server (escrow/money.py). */
export const feeOf = (minor: number, bps: number) => Math.floor((minor * bps + 5_000) / 10_000);
export const percent = (bps: number) => `${Number((bps / 100).toFixed(2))}%`;

/** A typed percentage (up to two decimals) as basis points, or null. */
export function bpsOf(text: string): number | null {
  const p = text.trim().replace(",", ".");
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(p)) return null;
  const bps = Math.round(Number(p) * 100);
  return bps <= 10_000 ? bps : null;
}
/** Dividing several steps is summed step by step (the buyer's part of each is rounded down), like the server. */
export function splitOf(deal: Deal, buyerBps: number): { buyer: number; seller: number; fee: number } {
  const open = (deal.milestones ?? []).filter((m) => !SETTLED.includes(m.state) && !(deal.rail === "card" && ["releasing", "payout_failed"].includes(m.state)));
  return open.reduce((sum, m) => {
    const buyer = Math.floor((m.amount_minor * buyerBps) / 10_000);
    const fee = feeOf(m.amount_minor - buyer, deal.fee_bps ?? 0);
    return { buyer: sum.buyer + buyer, seller: sum.seller + m.amount_minor - buyer - fee, fee: sum.fee + fee };
  }, { buyer: 0, seller: 0, fee: 0 });
}

const STATES: Record<string, string> = {
  draft: "Draft", proposed: "Waiting for signatures", accepted: "Signed, not paid yet", funding_held: "Payment being checked",
  funded: "Paid, work can start", in_progress: "Work in progress", disputed: "In dispute", settling: "Money on its way",
  released: "Paid out", refunded: "Refunded", closed: "Finished", cancelled: "Cancelled",
};
export const stateWord = (s: string) => STATES[s] ?? s.replace(/_/g, " ");

const STEPS: Record<string, string> = {
  pending: "Not delivered", delivered: "Delivered", releasing: "Money on its way", payout_failed: "Payment stopped",
  released: "Paid to the seller", refunded: "Back to the buyer", split: "Divided",
};
export const stepWord = (s: string) => STEPS[s] ?? s.replace(/_/g, " ");
export const roleWord = (r: string | null | undefined, mine?: string) =>
  r && r === mine ? "you" : r === "buyer" ? "the buyer" : r === "seller" ? "the seller" : r === "arbiter" ? "the arbiter" : r === "staff" ? "Agora staff" : r === "agent" ? "the AI agent" : "Agora";
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export const CONDITIONS: Record<string, { label: string; hint: string }> = {
  both_sign_off: { label: "The buyer looks and approves", hint: "The buyer approves the delivery. If they say nothing until the review time ends, the seller is paid." },
  hash_match: { label: "It is exactly one agreed file", hint: "Paid as soon as the seller delivers the file you name here. Its fingerprint is compared, not its content." },
  deadline: { label: "Delivered by a fixed date", hint: "Delivery is only possible until the date. The buyer still approves it." },
  seal_unsealed: { label: "A sealed result is opened", hint: "Paid once the sealed result with this id is open." },
  referee_check: { label: "An agreed referee check passes", hint: "The result comes from the Referee feature." },
  score_threshold: { label: "A score reaches a number", hint: "The score comes from the Score or House Exam feature." },
};
export const conditionWord = (c: string) => CONDITIONS[c]?.label ?? c.replace(/_/g, " ");

export function nameOf(deal: Deal, id: string | null | undefined): string {
  if (!id) return "Nobody";
  return deal.people?.[id]?.name || "A member";
}
export const buyerId = (deal: Deal) => deal.buyer_group_id ?? deal.buyer_id;

const when = (iso: string | null | undefined) => (iso ? formatAbsolute(iso) : "");
const earliest = (ms: Milestone[], key: "auto_release_at" | "auto_refund_at") =>
  ms.map((m) => m[key]).filter((x): x is string => !!x).sort()[0];

export interface Next { title: string; text: string; mine: boolean }

/** What happens next, for the person looking. `mine`: the deal waits for them. */
export function nextStep(deal: Deal): Next {
  const me = deal.your_role, buyer = me === "buyer", seller = me === "seller", arbiter = me === "arbiter";
  const other = buyer ? "the seller" : "the buyer";
  const ms = deal.milestones ?? [];
  const asked = deal.arbiter?.status === "nominated";
  const crypto = deal.rail === "crypto";
  if (arbiter && asked && PRE_FUNDING.includes(deal.state)) {
    return { mine: true, title: "Will you be the arbiter?", text: "You decide only if both sides end up in a dispute. Accept or decline below." };
  }
  if (deal.contested) return { mine: false, title: "The buyer's bank is reviewing the card payment", text: "No money of this deal moves until the bank has answered. This can take weeks." };
  if (deal.settlement && (buyer || seller) && deal.settlement.by_role !== me && [...PAID_STATES].includes(deal.state)) {
    return { mine: true, title: "An offer waits for your answer", text: `${cap(other)} offered how to divide the open money. Accept it, or decline and go on as before.` };
  }
  switch (deal.state) {
    case "draft": return { mine: !arbiter, title: "This deal is still a draft", text: "Check every term, then send it to the other side. Nothing is binding before both have signed." };
    case "proposed": {
      const signed = buyer ? deal.buyer_signed : seller ? deal.seller_signed : true;
      if (arbiter) return { mine: false, title: "The two sides are reading the terms", text: "They sign when they agree. You have nothing to do." };
      return signed ? { mine: false, title: `Waiting for ${other} to sign`, text: "You signed these terms. If they change anything, your signature falls away and you see the difference." }
        : { mine: true, title: "Read the terms and sign", text: "Your signature counts for exactly the terms below. You can also suggest a change." };
    }
    case "accepted": {
      if (asked) return { mine: false, title: "Waiting for the arbiter", text: "The named arbiter has to accept the role before money goes in." };
      if (crypto && !deal.address) return { mine: !arbiter, title: "The Bitcoin address is not ready", text: "Buyer, seller and arbiter each add the public key of their own wallet. The address is made from all three." };
      if (buyer && deal.buyer_group_id) {
        const v = deal.funding_vote?.fits ? deal.funding_vote.status : undefined;
        return v === "passed" ? { mine: true, title: "The group agreed: pay to start the work", text: "Any admin of the group can now pay from its wallet." }
          : v === "open" ? { mine: true, title: "Your group is voting on the payment", text: "When the vote passes, an admin can pay from the group's wallet." }
          : { mine: true, title: "Your group decides about the payment", text: "Open a vote on this deal. When it passes, an admin can pay from the group's wallet." };
      }
      if (buyer) return { mine: true, title: "Pay to start the work", text: crypto ? "Send the exact amount to the deal's address. You keep one of the three keys to it." : "The money is held in the seller's own account at the payment partner until you accept the work." };
      return { mine: seller && !crypto && deal.payout_ready === false && !deal.buyer_group_id, title: "Waiting for the buyer to pay", text: "Do not start before this page says the deal is paid." };
    }
    case "funding_held": return { mine: false, title: "Agora staff check the payment", text: "What arrived does not match the deal exactly. Staff accept it or send it back; you will be told." };
    case "funded":
    case "in_progress": {
      const failed = ms.some((m) => m.state === "payout_failed");
      if (failed) return { mine: true, title: "A payment stopped", text: "The payment partner could not make it. You can send it again below, to the same place." };
      if (needsMySignature(deal)) return { mine: true, title: "A Bitcoin payment waits for your signature", text: "Sign it in your own wallet, below. Two of the three keys have to sign." };
      const due = ms.filter((m) => m.state === "delivered"), open = ms.filter((m) => m.state === "pending");
      if (buyer && due.length) {
        const at = when(earliest(due, "auto_release_at"));
        return { mine: true, title: "Look at the delivery", text: `Approve it, ask for changes, or open a dispute.${at ? ` If you say nothing until ${at}, the seller is paid.` : ""}` };
      }
      if (seller && open.length) {
        const at = when(earliest(open, "auto_refund_at"));
        return { mine: true, title: "Deliver the work", text: `The deal is paid.${at ? ` What is not delivered by ${at} goes back to the buyer.` : " Mark each step delivered when it is done."}` };
      }
      if (due.length) return { mine: false, title: "Waiting for the buyer's answer", text: "If the buyer says nothing until the review time ends, the delivery is paid out by itself." };
      if (open.length) return { mine: false, title: "Waiting for the seller's delivery", text: "You are told as soon as a step is delivered." };
      return { mine: false, title: "Money on its way", text: crypto ? "The payment waits for a second signature or for the network." : "The payment partner is moving the money. Banks can take a few days." };
    }
    case "disputed": {
      const d = deal.dispute;
      if (needsMySignature(deal)) return { mine: true, title: "A Bitcoin payment waits for your signature", text: "Sign it in your own wallet, below." };
      if (arbiter && d?.decider === "arbiter") return { mine: true, title: "Your decision is needed", text: `Read both sides, then decide where the open money goes.${d.decide_by ? ` Please decide by ${when(d.decide_by)}.` : ""}` };
      const who = d?.decider === "arbiter" ? `The arbiter${d.decide_by ? ` has until ${when(d.decide_by)}` : ""}` : d?.decider === "governance" ? "The group mediators" : "Agora staff, or a mediator they name,";
      return { mine: false, title: "The money waits for a decision", text: `${who}${d?.decider === "arbiter" ? " to decide." : " decide."} All time limits stand still. You can still agree with each other at any time.` };
    }
    case "settling": return { mine: false, title: "Decided: money on its way", text: "The payment partner is moving the money. Banks can take a few days." };
    case "cancelled": return { mine: false, title: "This deal was cancelled", text: "Nobody owes anything on it. If a payment still arrives, it is sent back." };
    case "closed":
    case "released":
    case "refunded": return { mine: false, title: "This deal is finished", text: "The history and the receipts stay here." };
    default: return { mine: false, title: stateWord(deal.state), text: "" };
  }
}

export function needsMySignature(deal: Deal): boolean {
  const me = deal.your_role ?? "";
  return (deal.spends ?? []).some((s) => s.status === "pending" && !s.signed.includes(me) && (s.needs.includes(me) || (!!s.any_second_key && ["buyer", "seller", "arbiter"].includes(me))));
}

const FIELDS: Record<string, string> = {
  title: "Title", description: "Description", purpose: "Kind of work", currency: "Currency", total_minor: "Total price",
  "card.deliverable": "What is delivered", "card.check": "How it is checked", "card.licence": "Licence and ownership", "card.expertise": "Expertise an arbiter needs",
  "card.review_window_hours": "Time to review (hours)", "card.grace_hours": "Extra time after the delivery date (hours)", "card.delivery_deadline": "Delivery date",
};
const PART: Record<string, string> = { amount_minor: "price", description: "description", condition: "how it is accepted", params: "details of the check", deadline: "date" };
/** The name of a changed term. */
export function changeWords(field: string): string {
  const m = /^milestones\.(\d+)(?:\.(\w+))?$/.exec(field);
  if (m) return `Step ${Number(m[1]) + 1}${m[2] ? `: ${PART[m[2]] ?? m[2]}` : ""}`;
  return FIELDS[field] ?? cap(field.replace(/^card\./, "").replace(/_/g, " "));
}
/** A changed value as people read it. */
export function valueWords(field: string, v: unknown, currency: string): string {
  if (v === null || v === undefined || v === "") return "nothing";
  if (/amount_minor$|^total_minor$/.test(field)) return money(Number(v), currency);
  if (/deadline$/.test(field)) return when(String(v)) || String(v);
  if (/condition$/.test(field)) return conditionWord(String(v));
  if (field === "card.licence") {
    const l = v as { terms?: string; transfer_share_bps?: number };
    const owns = l.transfer_share_bps ? `${percent(l.transfer_share_bps)} of the ownership of the named work passes to the buyer` : "";
    return [l.terms, owns].filter(Boolean).join("; ") || "nothing";
  }
  if (/^milestones\.\d+$/.test(field)) { const s = v as Milestone; return `${s.description || "a step"}, ${money(s.amount_minor, currency)}`; }
  if (Array.isArray(v)) return v.join(", ") || "nothing";
  if (typeof v === "object") return Object.entries(v as object).map(([k, x]) => `${k.replace(/_/g, " ")}: ${String(x)}`).join(", ") || "nothing";
  return String(v);
}
