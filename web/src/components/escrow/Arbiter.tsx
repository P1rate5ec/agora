"use client";
// The arbiter: named by either side, or drawn by Agora (three names, each side strikes one). Their answer, stepping
// down, and their decision on a dispute. They can only divide the deal's money between its two sides.
import { useState } from "react";
import { escrow, type Deal } from "@/lib/api/escrow";
import { formatAbsolute } from "@/lib/format";
import { SegmentedControl } from "@/components/kit";
import { Ask, Go, Section, type Part } from "./parts";
import { KeyHelp } from "./Bitcoin";
import { PersonPicker, type Picked } from "./PersonPicker";
import { bpsOf, money, nameOf, PRE_FUNDING, splitOf } from "./words";

export function ArbiterPanel({ deal, act }: Part) {
  const [who, setWho] = useState<Picked | null>(null);
  const [change, setChange] = useState(false);
  const a = deal.arbiter?.status === "declined" ? null : deal.arbiter;
  const pre = PRE_FUNDING.includes(deal.state) && !deal.keys_fixed;
  const party = deal.your_role === "buyer" || deal.your_role === "seller";
  const draw = pre && !a ? deal.arbiter_draw : null;
  const mayName = pre && party && (!a || change);
  return (
    <Section title="Arbiter" glyph="decide">
      {a ? <p className="flush">{a.user_id && deal.your_role === "arbiter" ? "You" : nameOf(deal, a.user_id)}{a.status === "accepted" ? ", accepted" : ", asked and not answered yet"}</p>
        : <p className="small flush">{deal.arbiter ? "The named arbiter will not act. " : ""}{pre ? (deal.rail === "crypto" ? "Nobody yet. A Bitcoin deal needs an arbiter: theirs is the third key." : "Nobody yet. Without one, the group mediators or Agora staff decide a dispute.") : "No arbiter. The group mediators or Agora staff decide a dispute."}</p>}
      {!mayName && a && <p className="small muted flush">The arbiter decides only in a dispute, and can only divide the money between the buyer and the seller.</p>}
      {draw && !draw.done && party && <Draw deal={deal} act={act} />}
      {mayName && (
        <>
          <PersonPicker label="Choose an arbiter" value={who} onChange={setWho} exclude={[deal.buyer_id, deal.seller_id, a?.user_id]} hint="Someone with no tie to either side: not a connection, not in a shared group. They have to accept." />
          <div className="esc-actions">
            <Ask label="Name them" disabled={!who} primary title={`Name ${who?.name ?? ""} as arbiter?`} yes="Name them" onYes={async () => { const ok = await act(() => escrow.nameArbiter(deal.id, who!.id), "They were asked"); if (ok) { setWho(null); setChange(false); } return ok; }}>
              <p className="flush">They can read this deal from now on and are asked to accept.</p>
              {deal.state !== "draft" && <p className="small muted flush">The arbiter is part of the terms, so both sides sign again.</p>}
            </Ask>
            {!draw && !a && <Go onGo={() => act(() => escrow.drawArbiters(deal.id), "Three names were drawn")}>Let Agora draw three</Go>}
            {change && <Go ghost onGo={async () => setChange(false)}>Keep the current one</Go>}
          </div>
        </>
      )}
      {a && pre && party && !change && <div className="esc-actions"><button type="button" className="btn btn-sm" onClick={() => setChange(true)}>Choose someone else</button></div>}
      <StepDown deal={deal} act={act} />
    </Section>
  );
}

function Draw({ deal, act }: Part) {
  const d = deal.arbiter_draw!;
  return (
    <div className="stack" role="group" aria-label="Drawn arbiters">
      <p className="small flush">{d.you_struck ? "You struck one name. When the other side has struck one too, the last one is asked." : "Drawn at random from members with fitting expertise and no tie found. Each side strikes one name; the one left is asked."}</p>
      <ul className="plain esc-files">
        {d.candidates.map((c) => (
          <li key={c}><span className={d.available.includes(c) ? undefined : "muted"}>{nameOf(deal, c)}{d.available.includes(c) ? "" : d.you_struck === c ? " (you struck)" : " (struck by the other side)"}</span>
            {!d.you_struck && d.available.includes(c) && <Ask label="Strike" name={`Strike ${nameOf(deal, c)}`} title={`Strike ${nameOf(deal, c)}?`} yes="Strike" onYes={() => act(() => escrow.strikeArbiter(deal.id, c), "Struck")}>
              <p className="flush">They will not be the arbiter of this deal. You can strike only one name.</p></Ask>}</li>
        ))}
      </ul>
    </div>
  );
}

/** The person named: accept (Bitcoin: with a key) or decline. */
export function ArbiterAnswer({ deal, act }: Part) {
  const [key, setKey] = useState("");
  if (deal.your_role !== "arbiter" || deal.arbiter?.status !== "nominated" || !PRE_FUNDING.includes(deal.state)) return null;
  const crypto = deal.rail === "crypto";
  const bad = !!key && !/^0[23][0-9a-fA-F]{64}$/.test(key);
  return (
    <Section title="You were named arbiter" glyph="decide" note="If the two sides end up in a dispute, you read both and decide once: pay the seller, refund the buyer, or divide. The money can go nowhere else. You are not paid through this deal.">
      <ul className="small flush"><li>You have a few days to decide, and the case stands still until then.</li><li>You must have no tie to either side. If you know one of them, decline.</li>
        {crypto && <li>Your key is one of three. After a decision, or if one side disappears, you sign the payment in your own wallet.</li>}</ul>
      {crypto && <><div className="field"><label htmlFor="arb-pub">Your public key</label>
        <input id="arb-pub" type="text" autoComplete="off" spellCheck={false} value={key} aria-invalid={bad || undefined} onChange={(e) => setKey(e.target.value.trim())} />
        {bad && <span role="alert" className="small alert-error-text">A public key has 66 characters (0 to 9, a to f) and begins with 02 or 03.</span>}</div><KeyHelp /></>}
      <div className="esc-actions">
        <Go primary disabled={crypto && (!key || bad)} onGo={() => act(() => escrow.arbiterRespond(deal.id, true, crypto ? key : undefined), "You are the arbiter")}>Accept the arbiter role</Go>
        <Ask label="Decline" title="Decline the role?" yes="Decline" onYes={() => act(() => escrow.arbiterRespond(deal.id, false), "Declined")}><p className="flush">Both sides are told, without a reason, and name someone else. You will not see this deal any more.</p></Ask>
      </div>
    </Section>
  );
}

function StepDown({ deal, act }: Part) {
  if (deal.your_role !== "arbiter" || deal.arbiter?.status !== "accepted") return null;
  const live = [...PRE_FUNDING, "funded", "in_progress", "disputed"].includes(deal.state);
  if (!live || (deal.rail === "crypto" && !PRE_FUNDING.includes(deal.state))) return null;
  return <div className="esc-actions"><Ask danger label="Step down" title="Step down as arbiter?" yes="Step down" onYes={() => act(() => escrow.arbiterRespond(deal.id, false), "You stepped down")}>
    <p className="flush">{PRE_FUNDING.includes(deal.state) ? "Both sides are told and have to name someone else before money goes in." : "Both sides are told. Agora staff, or a mediator they name, decide a dispute instead."} You cannot take the role back.</p></Ask></div>;
}

/** Dispute: the arbiter's one decision, with the exact amounts before it is final. */
export function ArbiterDecision({ deal, act }: Part) {
  const [how, setHow] = useState<"pay_seller" | "refund_buyer" | "split">("pay_seller");
  const [share, setShare] = useState("50");
  if (deal.your_role !== "arbiter" || deal.state !== "disputed" || deal.dispute?.decider !== "arbiter") return null;
  const bps = how === "pay_seller" ? 0 : how === "refund_buyer" ? 10_000 : bpsOf(share);
  return (
    <Section title="Your decision" glyph="decide" note={`Compare the delivery with the written terms, nothing else.${deal.dispute.decide_by ? ` Decide by ${formatAbsolute(deal.dispute.decide_by)}; after that Agora staff can decide.` : ""}`}>
      <SegmentedControl label="Where the open money goes" value={how} onChange={(v) => setHow(v as typeof how)} options={[{ value: "pay_seller", label: "Seller" }, { value: "refund_buyer", label: "Buyer" }, { value: "split", label: "Divide" }]} />
      {how === "split" && <Share value={share} onChange={setShare} label="Share that goes back to the buyer (%)" />}
      <SplitSums deal={deal} bps={bps} />
      <div className="esc-actions"><Ask primary label="Decide" title="Decide this dispute?" yes="Decide for good" disabled={bps === null} onYes={() => act(() => escrow.arbiterDecide(deal.id, how, bps ?? undefined), "Decided")}>
        <SplitSums deal={deal} bps={bps} />
        <p className="flush"><strong>This is final.</strong> {deal.rail === "crypto" ? "The payment is then prepared for signing." : "The payment partner is told to pay at once."}</p></Ask></div>
    </Section>
  );
}

export function Share({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  const bad = bpsOf(value) === null;
  return (
    <div className="field"><label htmlFor="esc-share">{label}</label>
      <input id="esc-share" type="text" inputMode="decimal" className="esc-share" value={value} aria-invalid={bad || undefined} onChange={(e) => onChange(e.target.value)} />
      {bad && <span role="alert" className="small alert-error-text">Enter a number from 0 to 100, with at most two decimals.</span>}</div>
  );
}
export function SplitSums({ deal, bps }: { deal: Deal; bps: number | null }) {
  if (bps === null) return null;
  const s = splitOf(deal, bps);
  const billed = deal.rail === "card" && !deal.buyer_group_id; // the seller gets it all and is billed later
  return (
    <dl className="esc-sum" aria-live="polite">
      <div><dt>Back to the buyer</dt><dd>{money(s.buyer, deal.currency)}</dd></div>
      <div><dt>To the seller</dt><dd>{money(billed ? s.seller + s.fee : s.seller, deal.currency)}</dd></div>
      <div><dt>Agora&apos;s fee{billed ? ", billed to the seller separately" : ", on the seller's part"}</dt><dd>{money(s.fee, deal.currency)}</dd></div>
      {deal.rail === "crypto" && <div><dt>Network fee</dt><dd>comes off these amounts</dd></div>}
    </dl>
  );
}
