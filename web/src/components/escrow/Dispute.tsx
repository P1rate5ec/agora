"use client";
// When it goes wrong: open a dispute with evidence, add to the case, take it back; or end it together with an offer.
import { useState } from "react";
import Link from "next/link";
import { escrow, type Deal } from "@/lib/api/escrow";
import { formatAbsolute } from "@/lib/format";
import { SegmentedControl } from "@/components/kit";
import { Share, SplitSums } from "./Arbiter";
import { Ask, FilePrints, Go, PrintList, Section, Text, type Part, type Print } from "./parts";
import { bpsOf, cap, money, percent, roleWord } from "./words";

const party = (d: Deal) => d.your_role === "buyer" || d.your_role === "seller";

export function DisputeCase({ deal, act }: Part) {
  const d = deal.dispute;
  if (!d) return null;
  const open = d.open && deal.state === "disputed";
  return (
    <Section title={open ? "Dispute" : "Dispute (ended)"} glyph="report">
      <p className="small flush">{d.opened_by_role ? `${cap(roleWord(d.opened_by_role, deal.your_role))} opened it` : "Opened"}{d.opened_at ? ` on ${formatAbsolute(d.opened_at)}` : ""}.
        {open && ` ${WHO[d.decider ?? "staff"]}${d.decider === "staff" && d.mediator_named ? " A mediator was named." : ""}${d.decider === "arbiter" && d.decide_by ? ` Time until ${formatAbsolute(d.decide_by)}; after that Agora staff can decide.` : ""}`}</p>
      {open && d.decider === "governance" && <p className="small flush">The mediators read the case in <Link href="/governance">the group&apos;s votes and disputes</Link>.</p>}
      {d.resolution && <p className="small flush"><strong>{d.resolution.by === "parties" ? "Both sides agreed" : "Decided"}:</strong> {percent(d.resolution.buyer_bps)} of the open money back to the buyer, {percent(d.resolution.seller_bps)} to the seller.</p>}
      {d.notes.length > 0 && (
        <ol className="esc-notes" aria-label="What was written">
          {d.notes.map((n, i) => (
            <li key={i}><p className="small muted flush">{cap(roleWord(n.role, n.yours ? n.role : undefined))}, {formatAbsolute(n.at)}</p>
              <blockquote className="esc-quote">{n.text}</blockquote><PrintList prints={n.file_hashes} label={`Fingerprints of note ${i + 1}`} /></li>
          ))}
        </ol>
      )}
      {open && party(deal) && (
        <div className="esc-actions"><Note deal={deal} act={act} />
          {d.can_withdraw && <Ask label="Take the dispute back" title="Take the dispute back?" yes="Take it back" onYes={() => act(() => escrow.withdrawDispute(deal.id), "The dispute is closed")}>
            <p className="flush">The deal goes on where it stopped. The time limits start again from now, so nobody loses the time the dispute took.</p></Ask>}</div>
      )}
      {open && <p className="small muted flush">The arbiter, or whoever decides, reads everything written here. Your private messages are not part of it.</p>}
    </Section>
  );
}
const WHO: Record<string, string> = { arbiter: "The arbiter decides.", governance: "The mediators of the group decide.", staff: "Agora staff, or a mediator they name, decide." };

function Note({ deal, act }: Part) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<Print[]>([]);
  return (
    <Ask primary label="Add to the case" title="Add to the case" yes="Add" ready={!!text.trim()} onYes={async () => {
      const ok = await act(() => escrow.disputeNote(deal.id, text.trim(), files.map((f) => f.sha256)), "Added");
      if (ok) { setText(""); setFiles([]); }
      return ok;
    }}>
      <Text label="What should be known" value={text} onChange={setText} rows={5} max={5000} hint="Both sides and whoever decides read it. It cannot be changed later." />
      <FilePrints value={files} onChange={setFiles} label="Evidence files (optional)" />
    </Ask>
  );
}

export function OpenDispute({ deal, act }: Part) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<Print[]>([]);
  if (!party(deal) || deal.contested || !["funded", "in_progress"].includes(deal.state)) return null;
  const who = deal.arbiter?.status === "accepted" ? "The arbiter" : "The group mediators or Agora staff";
  return (
    <Ask danger label="Open a dispute" title="Open a dispute?" yes="Open the dispute" ready={!!text.trim()} onYes={() => act(() => escrow.dispute(deal.id, text.trim(), files.map((f) => f.sha256)), "The dispute is open")}>
      <p className="flush">Nothing is paid or refunded from now on, until {who.toLowerCase()} decided or you both agree. The open part is <strong>{money(deal.open_minor ?? deal.total_minor, deal.currency)}</strong>.</p>
      <Text label="What went wrong" value={text} onChange={setText} rows={5} max={5000} hint="Name the term that was not kept, and what you received instead." />
      <FilePrints value={files} onChange={setFiles} label="Evidence files (optional)" />
      <p className="small muted flush">Often a message, or &quot;Ask for changes&quot;, is faster.</p>
    </Ask>
  );
}

/** Ending the deal together: one side offers a division, the other accepts. Works before and during a dispute. */
export function Settlement({ deal, act }: Part) {
  const o = deal.settlement;
  if (!party(deal) || !["funded", "in_progress", "disputed"].includes(deal.state) || deal.contested) return null;
  if (!o) return null;
  const mine = o.by_role === deal.your_role;
  return (
    <Section title={mine ? "Your offer" : "An offer to end this deal"} glyph="bond" note={`${mine ? "You" : cap(roleWord(o.by_role))} offered this on ${formatAbsolute(o.at)} for the ${money(o.open_minor, deal.currency)} that is still open.`}>
      <SplitSums deal={deal} bps={o.buyer_bps} />
      {o.note && <blockquote className="small esc-quote">{o.note}</blockquote>}
      <div className="esc-actions">
        {!mine && <Ask primary label="Accept the offer" title="Accept this offer?" yes="Accept" onYes={() => act(() => escrow.acceptOffer(deal.id, o.id), "Agreed")}>
          <SplitSums deal={deal} bps={o.buyer_bps} /><p className="flush">The open steps end this way{deal.state === "disputed" ? ", and the dispute is over" : ""}. This is final.</p></Ask>}
        <Go onGo={() => act(() => escrow.withdrawOffer(deal.id), mine ? "Your offer is withdrawn" : "Declined")}>{mine ? "Take the offer back" : "Decline"}</Go>
      </div>
    </Section>
  );
}

export function Offer({ deal, act }: Part) {
  const [how, setHow] = useState("refund");
  const [share, setShare] = useState("50");
  const [note, setNote] = useState("");
  if (!party(deal) || deal.contested || deal.settlement || !deal.open_minor || !["funded", "in_progress", "disputed"].includes(deal.state)) return null;
  const bps = how === "refund" ? 10_000 : how === "pay" ? 0 : bpsOf(share);
  return (
    <Ask label="Offer to end the deal" title="How should the open money be divided?" yes="Send the offer" ready={bps !== null} onYes={() => act(() => escrow.offerSplit(deal.id, bps!, note.trim()), "The offer was sent")}>
      <p className="small muted flush">Still open: {money(deal.open_minor, deal.currency)}. What was already paid stays as it is. Nothing happens until the other side accepts.</p>
      <SegmentedControl label="Who gets it" value={how} onChange={setHow} options={[{ value: "refund", label: "All back" }, { value: "pay", label: "All paid" }, { value: "split", label: "Divide" }]} />
      {how === "split" && <Share value={share} onChange={setShare} label="Share that goes back to the buyer (%)" />}
      <SplitSums deal={deal} bps={bps} />
      <Text label="A word to the other side (optional)" value={note} onChange={setNote} max={1000} />
    </Ask>
  );
}
