"use client";
import Link from "next/link";
import { useEffect, useState, type ChangeEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, toast } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { download, encryptFile } from "@/lib/browserCrypto";
import { fingerprintFile } from "@/lib/evidence/fingerprint";
import { lookThenPay, type Purchase } from "@/lib/api/lookthenpay";
import { useApi } from "@/lib/useApi";
import type { GlyphName } from "@/lib/glyphs";
import { Facts, fileSize, money, NextStep, Person, Problem, Steps, useAction, usePersonName, One } from "@/components/deals/parts";
import { ClaimList } from "./ClaimList";
import { openPackage, safeName } from "./openPackage";
import { nextWords, statusOf, timeline, yourTurn } from "./words";

type Change = (p: Purchase) => void;
const POLL_MS = 5000;

/** Seller: choose the listed file, encrypt it here, send key and file. */
function HandOver({ p, onChange }: { p: Purchase; onChange: Change }) {
  const [step, setStep] = useState<string | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const a = useAction();
  async function send(f: File) {
    await a.run(async () => {
      try {
        setStep("Comparing with your listing…");
        const max = p.upload?.max_bytes ?? 200 * 1024 * 1024;
        if (f.size > max) throw new Error(`This file is larger than ${fileSize(max)}.`);
        if ((await fingerprintFile(f)) !== p.artifact_sha256) {
          throw new Error(`This is not the file you listed. Even one changed character makes it a different file.${p.descriptor.file_name ? ` Look for the original ${p.descriptor.file_name}.` : ""}`);
        }
        setStep("Encrypting on this device…");
        const locked = await encryptFile(f);
        const ready = await lookThenPay.deposit(p.id, locked.keyB64);
        setStep("Sending the encrypted file…");
        setPart(0);
        onChange(await lookThenPay.upload(p.id, locked.ciphertext, ready.upload?.chunk_bytes ?? p.upload?.chunk_bytes ?? 900_000, setPart));
        toast("File handed over");
      } finally {
        setStep(null);
        setPart(null);
      }
    });
  }
  return (
    <div className="stack">
      <div className="deal-file">
        <div className="field"><label htmlFor="ltp-give">{p.descriptor.file_name ? `Choose ${p.descriptor.file_name}` : "Choose the file you listed"}</label>
          <input id="ltp-give" type="file" disabled={a.busy} onChange={(e: ChangeEvent<HTMLInputElement>) => { a.setError(null); setFile(e.target.files?.[0] ?? null); }} /></div>
        {part !== null && <progress className="deal-bar" max={1} value={part} aria-label="Sending the file" />}
        {step && <p role="status" className="small" style={{ margin: 0 }}>{step}{part !== null ? ` ${Math.round(part * 100)}%` : ""} Keep this page open.</p>}
      </div>
      <Problem error={a.error} />
      <div><button type="button" className="btn btn-primary" disabled={!file || a.busy} onClick={() => file && void send(file)}>{a.busy ? "Working…" : a.error ? "Try again" : "Encrypt and hand over"}</button></div>
    </div>
  );
}

/** Buyer: start the card payment. */
function Pay({ p, reload }: { p: Purchase; reload: () => void }) {
  const [out, setOut] = useState<{ url: string | null } | null>(null);
  const a = useAction();
  const price = money(p.price_minor, p.currency);
  if (out) {
    return out.url ? (
      <div className="stack"><p role="status">The payment page opens at our card partner. Come back here when you have paid: this page updates by itself.</p>
        <div><a className="btn btn-primary" href={out.url} target="_blank" rel="noopener noreferrer">Open the payment page</a></div></div>
    ) : <p role="status">Your payment has been started. This page updates by itself as soon as the card partner confirms it.</p>;
  }
  return (
    <div className="stack">
      <Problem error={a.error} />
      <div><ConfirmButton className="deal-go" danger={false} label={`Pay ${price}`} yesLabel={`Yes, pay ${price}`} question={`You agree to the claims, the terms of use and the price of ${price}, and go on to the card payment.`}
        onConfirm={async () => { await a.run(async () => { const r = await lookThenPay.fund(p.id); setOut({ url: r.checkout_url ?? null }); reload(); }); }} /></div>
      {a.error && p.deal_id && <p className="small">The <Link href={`/escrow/${encodeURIComponent(p.deal_id)}`}>Deal Card</Link> shows whether something is still missing, for example the seller&apos;s payout account.</p>}
    </div>
  );
}

function Check({ p, onChange }: { p: Purchase; onChange: Change }) {
  const a = useAction();
  const again = p.next === "retry";
  return (
    <div className="stack">
      {a.busy && <p role="status" className="small">Checking every claim. This can take some minutes for a large file.</p>}
      <Problem error={a.error} />
      <div><ConfirmButton className="deal-go" danger={false} label={again ? "Try the release again" : "Check the claims"} yesLabel={again ? "Try again" : "Check and settle"}
        question={again ? "The payment and the file are released together." : "This settles the purchase: the payment is released if every claim passes, and returned if one fails. It cannot be undone."}
        onConfirm={async () => { await a.run(async () => onChange(await lookThenPay.check(p.id))); }} /></div>
    </div>
  );
}

function Receive({ p, onChange }: { p: Purchase; onChange: Change }) {
  const a = useAction();
  const [step, setStep] = useState<string | null>(null);
  const had = p.history.some((h) => h.step === "downloaded");
  return (
    <div className="stack">
      {step && <p role="status" className="small">{step}</p>}
      <Problem error={a.error} />
      <div><button type="button" className="btn btn-primary" disabled={a.busy} onClick={() => void a.run(async () => {
        try {
          setStep("Downloading the encrypted file…");
          const [{ key_b64 }, blob] = await Promise.all([lookThenPay.key(p.id), lookThenPay.file(p.id)]);
          setStep("Opening it and comparing it with the checked file…");
          const plain = await openPackage(blob, key_b64, p.artifact_sha256);
          download(new Blob([plain]), safeName(p.descriptor.file_name, "agora-file"));
          onChange(await lookThenPay.received(p.id));
          toast("Saved. It is exactly the file that was checked.");
        } finally { setStep(null); }
      })}>{a.busy ? "Working…" : had ? "Download again" : "Download the file"}</button></div>
    </div>
  );
}

const LOOK: Record<Purchase["next"], GlyphName> = { hand_over: "send", wait_for_file: "wait", pay: "pay", wait_for_payment: "wait", check: "verify", wait_for_decision: "dispute", retry: "again", download: "deposit", done: "done" };

function StopButton({ p, onChange }: { p: Purchase; onChange: Change }) {
  const a = useAction();
  const paid = p.money === "held" || p.state === "exchange_failed";
  return (
    <div className="stack">
      <div><ConfirmButton label={paid ? "Stop and return the money" : "Cancel this purchase"} yesLabel={paid ? "Stop and refund" : "Cancel it"}
        question={paid ? `The buyer gets ${money(p.price_minor, p.currency)} back and the file is erased. This cannot be undone.` : "Nothing has been paid. Any file that was handed over is erased. This cannot be undone."}
        onConfirm={async () => { await a.run(async () => onChange(await lookThenPay.stop(p.id))); }} /></div>
      <Problem error={a.error} />
    </div>
  );
}

function Body({ p, onChange, reload }: { p: Purchase; onChange: Change; reload: () => void }) {
  const other = usePersonName(p.role === "buyer" ? p.seller_id : p.buyer_id);
  const words = nextWords(p, other === "A member" ? (p.role === "buyer" ? "the seller" : "the buyer") : other);
  const tone = p.next === "download" || (p.state === "exchanged" && p.role === "seller") ? "good" : p.next === "done" ? "ended" : yourTurn(p) ? "turn" : "wait";
  const tested = Object.keys(p.results).length > 0;
  return (
    <div className="deal-cols">
      <div className="stack">
        <NextStep title={words.title.charAt(0).toUpperCase() + words.title.slice(1)} text={words.text.charAt(0).toUpperCase() + words.text.slice(1)} tone={tone}
          glyph={p.next === "done" && p.state !== "exchanged" ? "stop" : LOOK[p.next]}>
          {p.next === "hand_over" && <HandOver p={p} onChange={onChange} />}
          {p.next === "pay" && <Pay p={p} reload={reload} />}
          {(p.next === "check" || p.next === "retry") && <Check p={p} onChange={onChange} />}
          {p.next === "download" && <Receive p={p} onChange={onChange} />}
          {p.next === "wait_for_payment" && p.deal_id && <p className="small">To be paid you need a payout account. <Link href={`/escrow/${encodeURIComponent(p.deal_id)}`}>Set it up on the Deal Card</Link> if you have not done so.</p>}
          {p.next === "wait_for_decision" && p.deal_id && <div><Link className="btn" href={`/escrow/${encodeURIComponent(p.deal_id)}`}>Open the Deal Card</Link></div>}
          {["cancelled", "expired"].includes(p.state) && p.role === "buyer" && <div><Link className="btn" href={`/look-then-pay/${encodeURIComponent(p.listing_id)}`}>Go to the listing</Link></div>}
        </NextStep>
        <section className="card stack" aria-label="Claims">
          <CardTitle as="h2">{tested ? "The result of the check" : "What is checked"}</CardTitle>
          <ClaimList claims={p.assertions} results={p.results} />
        </section>
        {p.can_stop && <StopButton p={p} onChange={onChange} />}
      </div>
      <div className="stack">
        <section className="card stack" aria-label="Progress"><CardTitle as="h2">Progress</CardTitle><Steps label="Progress" items={timeline(p)} /></section>
        <section className="card" aria-label="Details">
          <Facts items={[
            [p.role === "buyer" ? "Seller" : "Buyer", <Person key="o" id={p.role === "buyer" ? p.seller_id : p.buyer_id} />], ["Price", money(p.price_minor, p.currency)],
            ["File", [p.descriptor.file_name, p.descriptor.file_size ? fileSize(p.descriptor.file_size) : ""].filter(Boolean).join(" · ")],
            ["What the buyer may do with it", p.descriptor.licence],
            ["Payment", p.deal_id ? <Link key="d" href={`/escrow/${encodeURIComponent(p.deal_id)}`}>Deal Card</Link> : null],
          ]} />
        </section>
      </div>
    </div>
  );
}

export function PurchaseView({ id }: { id: string }) {
  const state = useApi(() => lookThenPay.purchase(id), [id]);
  const { data: p, reload } = state;
  const waiting = !!p && ["wait_for_file", "wait_for_payment", "wait_for_decision", "pay"].includes(p.next);
  useEffect(() => {  // the other side (or the card partner) moves the purchase on: look again while the page is open
    if (!waiting) return;
    const t = setInterval(() => { if (document.visibilityState !== "hidden") reload(); }, POLL_MS);
    return () => clearInterval(t);
  }, [waiting, reload]);
  return (
    <>
      <PageHeader title={p?.title ?? "Purchase"} topBarTitle="Purchase" showTitleOnPhone back={{ href: `/look-then-pay?tab=${p?.role === "seller" ? "selling" : "buying"}`, label: p?.role === "seller" ? "Selling" : "Buying" }}
        actions={p ? <span className="tag tag-status">{statusOf(p)}</span> : undefined} />
      <One state={state} title="This purchase is not here" back={{ href: "/look-then-pay?tab=buying", label: "My purchases" }}>{(d) => <Body p={d} onChange={state.setData} reload={reload} />}</One>
    </>
  );
}
