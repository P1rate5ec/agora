"use client";
// The two pages around a payment: the practice payment page (dev and test servers only) and the page people come back to.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { payments, type CheckoutView } from "@/lib/api/payments";
import { moneyText } from "@/lib/money";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader, StatusTag } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState } from "@/components/kit";
import { Problem, useAction, useOpenCheckout } from "./bits";
import { STATE_LABEL, stateText } from "./TopUps";
import s from "./payments.module.css";

const back = (c?: CheckoutView) => (c && surveyOf(c) ? `/surveys/${encodeURIComponent(surveyOf(c)!)}` : c?.group_id ? `/payments?group=${encodeURIComponent(c.group_id)}` : c?.owner_kind === "pool" ? "/payments?tab=pool" : "/payments");
/** A one-off payment names what it was for. */
const surveyOf = (c: CheckoutView) => (c.purpose?.startsWith("surveys:") ? c.purpose.slice(8) : null);
const textOf = (c: CheckoutView) => (surveyOf(c) && c.state === "paid" ? "The payment arrived. Your survey is published by itself, or goes to review if it is sponsored."
  : surveyOf(c) && c.state === "refunded" ? "Your survey could not be published, so the payment is on its way back to your card. Banks can take a few days." : stateText(c));
const backLabel = (c: CheckoutView) => (surveyOf(c) ? "Open my survey" : c.group_id ? "Open the group's wallet" : c.owner_kind === "pool" ? "Open the shared pool" : "Open my wallet");
const POLL_MS = 5000, POLLS = 12;

export function ReturnScreen() {
  const id = useSearchParams().get("checkout") ?? "";
  return (
    <>
      <PageHeader title="Your payment" back={{ href: "/payments", label: "Wallet" }} actions={<PreviewTag />} />
      {id ? <Result id={id} /> : <EmptyState glyph="pay" title="Which payment?" text="Open your wallet: every top-up and its state is listed there." actions={[{ label: "Open my wallet", href: "/payments" }]} />}
    </>
  );
}

function Result({ id }: { id: string }) {
  const first = useApi(() => payments.checkout(id).then((c) => (c.state === "waiting" ? payments.checkCheckout(id).catch(() => c) : c)), [id]);
  const { data, setData } = first;
  const { busy, err, run } = useAction();
  const go = useOpenCheckout();
  const [polls, setPolls] = useState(0);
  const waiting = data?.state === "waiting";
  // The partner's message can take a moment: look again a few times, then leave it to the button.
  useEffect(() => {
    if (!waiting || polls >= POLLS) return;
    const t = setTimeout(() => { void payments.checkout(id).then(setData, () => undefined).finally(() => setPolls((n) => n + 1)); }, POLL_MS);
    return () => clearTimeout(t);
  }, [waiting, polls, id, setData]);
  return (
    <Async state={first} skeletonCount={1}>
      {(c) => (
        <section className={`card stack ${s.checkout}`} aria-label="Payment">
          <div role="status" className="stack">
            <div className={s.head}><p className={s.big}>{moneyText(c.amount_minor, c.currency)}</p><StatusTag status={c.state} label={STATE_LABEL[c.state]} /></div>
            <p style={{ margin: 0 }}>{c.state === "waiting" && polls < POLLS ? "Waiting for the payment partner to confirm. This page looks again by itself. If you did not pay, nothing was charged." : textOf(c)}</p>
          </div>
          <Problem text={err} />
          <div className={s.acts}>
            <Link className={`btn${c.state === "waiting" ? "" : " btn-primary"}`} href={back(c)}>{backLabel(c)}</Link>
            {c.state === "waiting" && <button type="button" className="btn" disabled={busy} onClick={() => run(async () => setData(await payments.checkCheckout(id)))}>{busy ? "Checking…" : "Check now"}</button>}
            {c.state === "waiting" && c.url && <button type="button" className="btn btn-ghost" onClick={() => run(async () => go(c.url!))}>Back to the payment page</button>}
          </div>
        </section>
      )}
    </Async>
  );
}

/** Stands in for the partner's payment page. The server answers 404 outside dev and test. */
export function PracticeScreen() {
  const { ref } = useParams<{ ref: string }>();
  const id = decodeURIComponent(ref).replace(/^fake_cs_/, "");
  const router = useRouter();
  const state = useApi(() => payments.checkout(id), [id]);
  const { busy, err, run } = useAction();
  const sent = useRef(false);
  const finish = (outcome: "paid" | "expired") => run(async () => {
    if (sent.current) return;
    sent.current = true;
    try { await payments.simulate(id, outcome); } catch (x) { sent.current = false; throw x; }
    router.replace(`/payments/return?status=${outcome === "paid" ? "success" : "cancel"}&checkout=${encodeURIComponent(id)}`);
  });
  return (
    <>
      <PageHeader title="Practice payment page" topBarTitle="Practice" back={{ href: "/payments", label: "Wallet" }} actions={<PreviewTag />} />
      <Async state={state} skeletonCount={1}>
        {(c) => (
          <section className={`card stack ${s.checkout}`} aria-label="Practice payment">
            <p className="notice" role="note" style={{ margin: 0 }}>This page stands in for the payment partner while Agora is being tested. No card is asked for and no money moves.</p>
            <p className={s.big}>{moneyText(c.amount_minor, c.currency)}</p>
            {c.state !== "waiting" ? <><p style={{ margin: 0 }}>This payment is closed. {textOf(c)}</p><div><Link className="btn btn-primary" href={back(c)}>{surveyOf(c) ? "Back to the survey" : "Back to the wallet"}</Link></div></>
              : <div className={s.acts}>
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => finish("paid")}>{busy ? "Working…" : "Pretend to pay"}</button>
                  <button type="button" className="btn" disabled={busy} onClick={() => finish("expired")}>Give up</button>
                </div>}
            <Problem text={err} />
          </section>
        )}
      </Async>
    </>
  );
}
