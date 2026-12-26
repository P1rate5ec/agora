"use client";
/** The Deal Card: one deal on one page. What happens next comes first, then what you can do, the terms, and the record. */
import { useState } from "react";
import { ApiError } from "@/lib/api/http";
import { escrow, type Deal } from "@/lib/api/escrow";
import { PageHeader, StatusTag } from "@/components/ui";
import { NowBox, toast } from "@/components/kit";
import { ArbiterAnswer, ArbiterDecision, ArbiterPanel } from "./Arbiter";
import { KeyForm, Spends } from "./Bitcoin";
import { DisputeCase, Offer, OpenDispute, Settlement } from "./Dispute";
import { Funding, SellerPayouts } from "./Funding";
import { History, Receipts } from "./History";
import { Ask, Text, type Act, type Part } from "./parts";
import { Steps } from "./Steps";
import { DealFees } from "./Fees";
import { Terms } from "./Terms";
import { buyerId, money, nameOf, nextStep, PRE_FUNDING, stateWord } from "./words";

export { money } from "./words";
import { MoneySafety } from "@/components/MoneySafety";
import { ReportContent } from "@/components/ReportContent";

export function DealCard({ deal, onChange, onGone }: { deal: Deal; onChange: (d: Deal) => void; /** You no longer see this deal. */ onGone?: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const fail = (e: unknown) => {
    const text = e instanceof Error && e.message ? e.message : "That did not work. Try again.";
    setErr(text);
    toast({ message: text, tone: "error" });
  };
  const act: Act = async (fn, done) => {
    setErr(null);
    let ok = true;
    try { await fn(); } catch (e) { fail(e); ok = false; }
    try {
      onChange(await escrow.get(deal.id)); // also after an error: the other side may have moved the deal
    } catch (e) {
      if (ok && onGone && e instanceof ApiError && e.status === 404) { onGone(); return true; }
      if (ok) fail(e);
      return ok;
    }
    if (ok && done) toast({ message: done, tone: "success" });
    return ok;
  };
  const p: Part = { deal, act };
  const next = nextStep(deal);
  const pre = PRE_FUNDING.includes(deal.state);
  const role = deal.your_role;
  return (
    <article className="esc-page" aria-label="Deal Card">
      <PageHeader title={deal.title} topBarTitle="Deal" showTitleOnPhone back={{ href: "/escrow", label: "Deals" }} />
      <div className="esc-top">
        <p className="small muted flush">{role === "buyer" ? <>{deal.buyer_group_id ? `Your group ${nameOf(deal, buyerId(deal))} pays` : "You pay"} {nameOf(deal, deal.seller_id)}</> : role === "seller" ? <>You work for {nameOf(deal, buyerId(deal))}</> : <>You are the arbiter between {nameOf(deal, buyerId(deal))} and {nameOf(deal, deal.seller_id)}</>}
          {" · "}{deal.buyer_group_id ? "Group wallet" : deal.rail === "crypto" ? "Bitcoin, two of three keys" : "Card: payment on acceptance"}</p>
        <div className="esc-row-side"><div className="esc-price">{money(deal.total_minor, deal.currency)}</div><StatusTag status={deal.state} label={stateWord(deal.state)} /></div>
      </div>
      <Path deal={deal} />
      <div role="status" className="esc-next"><NowBox title={next.title} tone={next.mine ? "turn" : "wait"}><p>{next.text}</p></NowBox></div>
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
      {deal.state === "draft" && <Draft {...p} />}
      <ArbiterAnswer {...p} />
      <ArbiterDecision {...p} />
      <Settlement {...p} />
      <Spends {...p} />
      <SellerPayouts {...p} />
      {deal.rail === "crypto" && !deal.keys_fixed && pre && <KeyForm {...p} />}
      <Funding {...p} />
      {!pre && deal.state !== "cancelled" && <Steps {...p} />}
      <DisputeCase {...p} />
      <Terms {...p} />
      {(pre || deal.state === "cancelled") && <Steps {...p} />}
      <ArbiterPanel {...p} />
      {deal.rail === "crypto" && !(!deal.keys_fixed && pre) && <KeyForm {...p} />}
      <End {...p} />
      <Receipts deal={deal} />
      <DealFees deal={deal} />
      <History deal={deal} act={act} />
      <MoneySafety />
      {deal.notice && <p className="small muted" role="note">{deal.notice}</p>}
      <div><ReportContent parts={[{ surface: "escrow:deal", id: deal.id, what: "the agreement" }, ...(deal.milestones ?? []).map((m) => ({ surface: "escrow:milestone", id: m.id, what: `step ${m.position + 1}` }))]} /></div>
    </article>
  );
}

const PATH = ["Terms", "Signed", "Paid", "Work", "Done"];
function Path({ deal }: { deal: Deal }) {
  if (deal.state === "cancelled") return null;
  const at = { draft: 0, proposed: 0, accepted: 2, funding_held: 2, funded: 3, in_progress: 3, disputed: 3 }[deal.state] ?? 5;
  return (
    <ol className="esc-path" aria-label="Progress">
      {PATH.map((w, i) => {
        const now = i === Math.min(at, 4) && at < 5;
        return <li key={w} className={now ? "is-now" : i < at ? "is-done" : undefined} aria-current={now ? "step" : undefined}>{w}<span className="sr-only">{now ? " (now)" : i < at ? " (done)" : " (later)"}</span></li>;
      })}
    </ol>
  );
}

function Draft({ deal, act }: Part) {
  const other = deal.your_role === "seller" ? nameOf(deal, buyerId(deal)) : nameOf(deal, deal.seller_id);
  if (deal.your_role === "arbiter") return null;
  return (
    <div className="esc-actions">
      <Ask primary label="Send to the other side" title={`Send this deal to ${other}?`} yes="Send" onYes={() => act(() => escrow.propose(deal.id), "Sent")}>
        <p className="flush">{other} is told and can read the terms, sign them or suggest changes. You sign separately.</p></Ask>
    </div>
  );
}

/** Ways out of the deal: cancel before payment; afterwards agree on an end, or open a dispute. */
function End({ deal, act }: Part) {
  const [why, setWhy] = useState("");
  const role = deal.your_role;
  if (role !== "buyer" && role !== "seller") return null;
  if (PRE_FUNDING.includes(deal.state)) {
    return (
      <div className="esc-actions">
        <Ask danger label={deal.state === "draft" ? "Discard the draft" : "Cancel the deal"} title={deal.state === "draft" ? "Discard this draft?" : "Cancel this deal?"} yes={deal.state === "draft" ? "Discard it" : "Cancel the deal"} onYes={() => act(() => escrow.cancel(deal.id, why.trim()), "Cancelled")}>
          <p className="flush">Nobody has paid yet, so nobody owes anything. A cancelled deal cannot be opened again.{deal.keys_fixed ? " If coins were already sent to the address, they can be returned from this page afterwards." : ""}</p>
          {deal.state !== "draft" && <Text label="Reason for the other side (optional)" value={why} onChange={setWhy} max={500} rows={2} />}
        </Ask>
      </div>
    );
  }
  if (!["funded", "in_progress", "disputed"].includes(deal.state)) return null;
  return <div className="esc-actions" role="group" aria-label="Ways to end the deal"><Offer deal={deal} act={act} /><OpenDispute deal={deal} act={act} /></div>;
}
