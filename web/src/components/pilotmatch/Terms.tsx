"use client";
import Link from "next/link";
import { When } from "@/lib/format/When";
import { formatDay } from "@/lib/format";
import { Facts, PlainText } from "@/components/missingpiece/common";
import type { Agreement, CheckinStatus, Evaluation, InviteStatus, PilotOffers, PilotOutcome, PilotTerms } from "@/lib/api/pilotmatch";

export const EVALUATION_LABELS: Record<Evaluation, string> = {
  none: "The lab's own judgement", score: "An Agora scoring sheet", neutral_ground: "A neutral test on Agora",
};
export const INVITE_LABELS: Record<InviteStatus, string> = {
  invited: "Waiting for an answer", accepted: "Trying it", declined: "Said no", completed: "Finished", expired: "No answer in time",
};
export const CHECKIN_LABELS: Record<CheckinStatus, string> = { on_track: "Going well", blocked: "Stuck", done: "Done" };
export const PILOT_OUTCOMES: Record<PilotOutcome, string> = { worked: "It worked", partly: "It partly worked", did_not: "It did not work" };
export const PILOT_STATUS = { draft: "Draft", open: "Looking for labs", closed: "Closed" } as const;

export const money = (cents: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);

export function offerText(o: Partial<PilotOffers>): string {
  return [o.free_access && "Free access to the tool", o.coauthorship && "Co-authorship, if there is a paper", o.payment_minor ? `${money(o.payment_minor)} per lab` : "", o.support]
    .filter(Boolean).join("\n") || "Nothing beyond trying the tool";
}
const windowText = (from: string | null, to: string | null) => (from && to ? `${formatDay(from)} to ${formatDay(to)}` : to ? `Until ${formatDay(to)}` : from ? `From ${formatDay(from)}` : "No fixed dates");

/** What a lab would say yes to, in full. */
export function PilotTermsView({ p }: { p: PilotTerms }) {
  return (
    <>
      <PlainText text={p.tool_description} />
      <Facts rows={[["Field", p.field], ["Method", p.method], ["What the lab needs", p.requirements], ["Time", p.time_needed], ["When", windowText(p.window_start, p.window_end)],
        ["The lab gets", offerText(p.offers)], ["Where the data stays", p.data_terms.where_data_stays || "Not stated. Ask before you say yes."],
        ["How results are judged", EVALUATION_LABELS[p.data_terms.evaluation ?? "none"]]]} />
    </>
  );
}

/** The frozen copy both sides agreed to. */
export function AgreementView({ a, dealId, paymentSetUp }: { a: Agreement; dealId?: string | null; paymentSetUp?: boolean | null }) {
  return (
    <details className="mp-section">
      <summary>What you both agreed on, <When at={a.accepted_at} day /></summary>
      <Facts rows={[["Tool", `${a.title}\n${a.tool}`], ["Lab", a.lab_name], ["What the lab needs", a.requirements], ["Time", a.time_needed], ["When", windowText(a.window[0], a.window[1])],
        ["The lab gets", offerText(a.offers)], ["Where the data stays", a.data_terms.where_data_stays], ["How results are judged", EVALUATION_LABELS[a.data_terms.evaluation ?? "none"]]]} />
      {dealId ? <p className="mp-text"><Link href={`/escrow/${encodeURIComponent(dealId)}`}>Open the payment deal</Link>: both sides still sign it there.</p>
        : paymentSetUp === false && <p className="notice" role="note">Payment was offered, but it is not set up on Agora. Nobody is charged or paid here.</p>}
      <p className="mp-hash muted">{a.statement} This copy cannot change; its fingerprint is <code>{a.sha256}</code></p>
    </details>
  );
}
