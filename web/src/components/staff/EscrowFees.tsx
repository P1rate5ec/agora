"use client";
// Admins: Agora's fees on card deals. The money of a deal never passes through Agora, so its fee is billed by hand:
// send the invoice with your own tool, then record here what happened to it.
import { useState } from "react";
import { FEE_STATE } from "@/components/escrow/Fees";
import { money } from "@/components/escrow/words";
import { Select } from "@/components/kit";
import { staffEscrow, type StaffFee } from "@/lib/api/staffEscrow";
import { timeAgo } from "@/components/ui";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList } from "./staffKit";

const SHOW = ["due", "invoiced", "credit", "paid", "waived", "collected", "void", "settled"];

export function EscrowFees() {
  const [show, setShow] = useState("due");
  const q = useStaffList(() => staffEscrow.fees(show), [show]);
  const sums = (q.data?.totals ?? []).filter((t) => t.status === show);
  return (
    <StaffPanel title="Agora's fees" role="admin" state={q} isEmpty={(d) => d.lines.length === 0} empty="No fee in this state."
      note="One line for every accepted step. Nothing is charged from here: bill the seller, then record it."
      filter={<Select aria-label="Show fees" value={show} onChange={setShow} options={SHOW.map((s) => ({ value: s, label: FEE_STATE[s]! }))} />}>
      {(d) => (
        <>
          {sums.length > 0 && <p className="small flush">Together: <strong>{sums.map((t) => money(t.amount_minor, t.currency)).join(" and ")}</strong></p>}
          <StaffRows label="Agora's fees">{d.lines.map((f) => <Fee key={f.id} f={f} onDone={q.reload} />)}</StaffRows>
        </>
      )}
    </StaffPanel>
  );
}

function Fee({ f, onDone }: { f: StaffFee; onDone: () => void }) {
  const sum = money(f.amount_minor, f.currency);
  const act = (status: string, label: string, title: string, text: string, said: string, bill = false) => (
    <StaffAction key={status} label={label} name={`${label}: ${sum} of deal ${f.deal_id}`} title={title} confirm={label} primary={bill}
      fields={bill ? [{ name: "ref", label: "Number of the invoice", required: true, maxLength: 64 }] : [{ name: "note", label: "Note (optional)", maxLength: 500 }]}
      effect={<p>{text}</p>} run={async (v) => { await staffEscrow.setFee(f.id, status, v.ref ?? "", v.note ?? ""); return said; }} onDone={onDone} />
  );
  const open = f.status === "due" || f.status === "invoiced";
  return (
    <StaffRow label={`Fee ${f.id}`} title={<><strong>{sum}</strong> from {f.seller_name ?? "a member"}</>}
      meta={<>deal <Id>{f.deal_id}</Id> · seller <Id>{f.seller_id}</Id>{f.at && <> · {timeAgo(f.at)}</>}{f.invoice_ref && <> · invoice {f.invoice_ref}</>}{f.note && <> · {f.note}</>}</>}
      actions={<>
        {f.status === "due" && act("invoiced", "Billed", "Record the invoice?", `You sent the seller an invoice over ${sum}. They see its number and state.`, "Recorded as billed.", true)}
        {open && act("paid", "Paid", "Record the payment?", `The seller paid ${sum}. This closes the line.`, "Recorded as paid.")}
        {open && act("waived", "Do not charge", "Give up this fee?", `The seller will not be charged ${sum}. This closes the line.`, "Recorded. The seller is not charged.")}
        {f.status === "credit" && act("settled", "Given back", "Record that it was given back?", `The buyer's bank took this deal's money back after the fee was paid. Confirm that ${sum} went back to the seller.`, "Recorded as given back.")}
      </>} />
  );
}
