"use client";
// Paying for one survey: by card for exactly its price, or from a wallet. Nothing goes live before the payment is confirmed.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { SegmentedControl } from "@/components/kit";
import { useOpenCheckout } from "@/components/payments/bits";
import { payments } from "@/lib/api/payments";
import { money, surveys, type OwnedSurvey, type PayWay, type PublishResult } from "@/lib/api/surveys";

const POLL_MS = 5000, POLLS = 12;
type Need = Extract<PublishResult, { status: "payment_required" }>;

export function PayAndPublish({ survey: s, price, cardAvailable, off, onChange }: {
  survey: OwnedSurvey; /** The price in words, once known. */ price: string | null; cardAvailable: boolean; off: boolean; onChange: (s: OwnedSurvey) => void;
}) {
  const [way, setWay] = useState<PayWay>(cardAvailable ? "card" : "wallet");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [need, setNeed] = useState<Need | null>(null);
  const [polls, setPolls] = useState(0);
  const go = useOpenCheckout();
  const open = s.payment ?? null;
  const from = s.group_id ? "your group's wallet" : "your wallet";
  const wait = open?.checkout_id;

  // Someone who comes back from the payment page sees the survey go live by itself.
  useEffect(() => {
    if (!wait || polls >= POLLS) return;
    const t = setTimeout(() => {
      void surveys.get(s.id).then((n) => { if (n.status !== s.status || n.payment?.checkout_id !== wait) onChange(n); }, () => undefined).finally(() => setPolls((n) => n + 1));
    }, POLL_MS);
    return () => clearTimeout(t);
  }, [wait, polls, s.id, s.status, onChange]);

  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try { await fn(); } catch (x) { setErr(x instanceof Error ? x.message : "Something went wrong"); } finally { setBusy(false); }
  }
  const pay = () => run(async () => {
    let out: PublishResult;
    try { out = await surveys.publish(s.id, way); } catch (x) {
      const d = (x as { detail?: unknown }).detail as PublishResult | undefined; // 402 carries the payment page
      if (!d || typeof d !== "object" || d.status !== "payment_required") throw x;
      out = d;
    }
    if (out.status !== "payment_required") { onChange(await surveys.get(s.id)); return; }
    if (way === "card" && out.checkout.url) { go(out.checkout.url); return; }
    setNeed(out);
  });
  const look = () => run(async () => {
    const c = await payments.checkCheckout(wait!);
    const next = await surveys.get(s.id);
    onChange(next);
    if (next.status === "draft" && c.state === "waiting") setErr("The payment partner has not received a payment yet. If you did not pay, nothing was charged.");
  });
  const stop = () => run(async () => { await payments.cancelCheckout(wait!); onChange(await surveys.get(s.id)); });

  if (open) {
    return (
      <div className="stack" role="group" aria-label="Payment">
        <p className="alert" role="status" style={{ margin: 0 }}>Waiting for the payment of {money(open.amount_minor, open.currency)}. The survey is published by itself as soon as it is confirmed. If you did not pay, nothing was charged.</p>
        {err && <p role="alert" className="alert alert-error" style={{ margin: 0 }}>{err}</p>}
        <div className="row">
          {open.url && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => go(open.url!)}>Go to the payment page</button>}
          <button type="button" className="btn" disabled={busy} onClick={look}>{busy ? "Checking…" : "I paid: check now"}</button>
          <ConfirmButton label="Do not pay" danger={false} disabled={busy} yesLabel="Close the payment page" question="Close the payment page? Your draft is kept." onConfirm={stop} />
        </div>
      </div>
    );
  }
  return (
    <div className="stack" role="group" aria-label="Payment">
      {cardAvailable && !off && <SegmentedControl label="How to pay" value={way} onChange={(v) => { setWay(v as PayWay); setNeed(null); setErr(null); }}
        options={[{ value: "card", label: "By card, this survey only" }, { value: "wallet", label: s.group_id ? "From the group's wallet" : "From my wallet" }]} />}
      {!off && <p className="small muted" style={{ margin: 0 }}>{way === "card"
        ? `You pay ${price ?? "the posting price"} once, on the payment partner's page. If the survey is not published, the payment goes back to your card.`
        : `${price ?? "The posting price"} is taken from ${from}. If there is not enough in it, you are asked to top it up first.`}</p>}
      {need && (
        <div className="alert" role="status">
          <p>Posting costs {money(need.price_minor, need.currency)}. {s.group_id ? "The group's wallet" : "Your wallet"} is short by {money(need.shortfall_minor, need.currency)}.</p>
          <p className="row">{need.checkout.url && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => go(need.checkout.url!)}>Top up the wallet</button>}
            <Link className="btn btn-sm btn-ghost" href={s.group_id ? `/payments?group=${encodeURIComponent(s.group_id)}` : "/payments"}>Open the wallet</Link></p>
          <p className="small muted">Come back and publish once the top-up has arrived.</p>
        </div>
      )}
      {err && <p role="alert" className="alert alert-error" style={{ margin: 0 }}>{err}</p>}
      <div className="row">
        <ConfirmButton label="Pay and publish" danger={false} className="btn-primary" disabled={busy || off} yesLabel={price ? `Pay ${price}` : "Pay"}
          question={way === "card" ? `Post this survey for ${price ?? "the posting price"}, paid by card? You go to the payment page next.` : `Post this survey for ${price ?? "the posting price"}? It is charged once, from ${from}.`} onConfirm={pay} />
      </div>
    </div>
  );
}
