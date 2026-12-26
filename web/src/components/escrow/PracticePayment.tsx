"use client";
// Stands in for the pages of the payment partner (the buyer's card page, the seller's payout account) while Agora is being
// tested. The server answers 404 outside dev and test, and then this page has nothing to press.
import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { escrow, type PracticePage } from "@/lib/api/escrow";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { EmptyState } from "@/components/kit";
import { Async, PageHeader } from "@/components/ui";
import { Go } from "./parts";
import { money } from "./words";
import "@/styles/escrow.css";

export function PracticePayment() {
  const id = decodeURIComponent(useParams<{ dealId: string }>().dealId);
  const state = useApi(() => escrow.practice(id).catch((x: unknown) => {
    if (x instanceof ApiError && x.status === 404) return null;
    throw x;
  }), [id]);
  const deal = `/escrow/${encodeURIComponent(id)}`;
  return (
    <>
      <PageHeader title="Practice payment page" topBarTitle="Practice" back={{ href: deal, label: "Deal" }} />
      <Async state={state} skeletonCount={1}>
        {(p) => p ? <Page p={p} deal={deal} onChange={state.setData} />
          : <EmptyState glyph="pay" title="There is no practice page here" text="Payments on this server are made on the payment partner's own page. Open the deal to go there." actions={[{ label: "Open the deal", href: deal }]} />}
      </Async>
    </>
  );
}

function Page({ p, deal, onChange }: { p: PracticePage; deal: string; onChange: (p: PracticePage) => void }) {
  const router = useRouter();
  const [err, setErr] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const finish = async (outcome: "paid" | "failed") => {
    setErr(null);
    try {
      const next = await escrow.practicePay(p.deal_id, outcome);
      if (outcome === "paid") return router.replace(deal);
      setFailed(true);
      onChange(next);
    } catch (x) { setErr(x instanceof Error && x.message ? x.message : "That did not work. Try again."); }
  };
  const back = <Link className="btn btn-sm btn-primary" href={deal}>Back to the deal</Link>;
  return (
    <section className="card stack esc-section" aria-label="Practice payment">
      <p className="notice flush" role="note">This page stands in for the payment partner while Agora is being tested. No card or bank details are asked for and no money moves.</p>
      {p.your_role === "seller" ? <>
        <p className="flush" role="status">{p.payout_ready ? <>Your practice payout account is connected to <strong>{p.title}</strong>.</> : <>No payout account yet for <strong>{p.title}</strong>. Set it up from the deal.</>}</p>
        <div className="esc-actions">{back}</div>
      </> : <>
        <h2 className="esc-h">{p.title}</h2>
        <p className="esc-amount flush"><strong>{money(p.amount_minor, p.currency)}</strong></p>
        {failed && p.payable && <p className="alert flush" role="status">The practice payment failed, as you asked. The deal is still waiting to be paid.</p>}
        {p.payable ? <div className="esc-actions"><Go primary onGo={() => finish("paid")}>Pretend to pay</Go><Go onGo={() => finish("failed")}>Let the payment fail</Go>{failed && <Link className="btn btn-sm btn-ghost" href={deal}>Back to the deal</Link>}</div>
          : <><p className="flush">{p.state === "accepted" ? "The payment page was not opened from the deal yet." : "This deal is not waiting for a payment."}</p><div className="esc-actions">{back}</div></>}
      </>}
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
    </section>
  );
}
