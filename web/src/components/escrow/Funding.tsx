"use client";
// Paying for a signed deal, one panel per way to pay: card page, the group's vote and wallet, or the Bitcoin address.
import { useState, type ReactNode } from "react";
import Link from "next/link";
import { escrow, type FundOut } from "@/lib/api/escrow";
import { formatAbsolute } from "@/lib/format";
import { Select } from "@/components/kit";
import { Ask, Copy, Go, Qr, Section, type Part } from "./parts";
import { btc, minorText, money, nameOf } from "./words";

export function Funding({ deal, act }: Part) {
  const buyer = deal.your_role === "buyer";
  if (deal.rail === "crypto") return <Deposit deal={deal} act={act} />;
  if (deal.state !== "accepted" && !(buyer && deal.buyer_group_id && deal.state === "proposed")) return null;
  if (deal.your_role === "seller" && !deal.buyer_group_id) return null; // <SellerPayouts> speaks to them
  if (!buyer) return null;
  return deal.buyer_group_id ? <GroupPay deal={deal} act={act} /> : <CardPay deal={deal} act={act} />;
}

/** The partner's page opens beside the deal. The practice page of a test server is one of ours: it opens in place. */
function PartnerPage({ href, children }: { href: string; children: ReactNode }) {
  const own = practicePath(href);
  return own ? <Link className="btn btn-primary btn-sm" href={own}>{children}</Link>
    : <a className="btn btn-primary btn-sm" href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
}
export function practicePath(url: string): string | null {
  try {
    const { pathname } = new URL(url, "http://localhost");
    return /^\/escrow\/practice\/[^/]+$/.test(pathname) ? pathname : null;
  } catch { return null; }
}

const waitsForArbiter = (s?: string) => s === "nominated";

function CardPay({ deal, act }: Part) {
  const [out, setOut] = useState<FundOut | null>(null);
  const wait = waitsForArbiter(deal.arbiter?.status);
  const refresh = () => act(async () => undefined);
  return (
    <Section title={`Pay ${money(deal.total_minor, deal.currency)}`} glyph="pay" note="Payment on acceptance: the money goes to the seller's own account at the payment partner and is paid out to them when you accept the work. Agora never holds it.">
      {wait && <p className="small flush">The arbiter has to accept the role first.</p>}
      {!out && <div className="esc-actions"><Go primary disabled={wait} onGo={() => act(async () => setOut(await escrow.fund(deal.id)))}>{deal.payment_open ? "Open the payment page again" : "Pay by card"}</Go></div>}
      {out && (out.checkout_url
        ? <div className="stack" role="status"><p className="small flush">The payment partner&apos;s page asks for your card. Agora never sees the number.</p>
          <div className="esc-actions"><PartnerPage href={out.checkout_url}>Open the payment page</PartnerPage><Go onGo={refresh}>I have paid, check now</Go></div></div>
        : <div className="stack" role="status"><p className="small flush">The payment was started at the card partner. This page says &quot;paid&quot; as soon as the partner confirms it.</p>
          <div className="esc-actions"><Go onGo={refresh}>Check now</Go></div></div>)}
      <p className="small muted flush">A payment that fails can be repeated. If the terms change or the deal is cancelled before you pay, anything that still arrives is sent back.</p>
    </Section>
  );
}

function GroupPay({ deal, act }: Part) {
  const v = deal.funding_vote;
  const passed = v?.status === "passed" && v.fits;
  const group = nameOf(deal, deal.buyer_group_id);
  const wait = waitsForArbiter(deal.arbiter?.status);
  const ask = <Go primary={!passed} onGo={() => act(() => escrow.fundingVote(deal.id), "The vote is open")}>Open the group vote</Go>;
  return (
    <Section title={`${group} pays ${money(deal.total_minor, deal.currency)}`} glyph="vote" note="Money from the group's wallet needs a vote of the group on exactly these terms. When it has passed, any admin of the group can pay.">
      {!v && <><p className="small flush">No vote yet.</p><div className="esc-actions">{ask}</div></>}
      {v && !v.fits && <><p className="small flush">The terms changed after the last vote, so it does not count for this deal any more. Ask the group again.</p><div className="esc-actions">{ask}</div></>}
      {v?.fits && v.status === "open" && <><p className="small flush" role="status">The vote is open.{tally(v.tally)}</p>
        <div className="esc-actions"><Link className="btn btn-sm btn-primary" href="/governance">Go to the group&apos;s votes</Link><Go onGo={() => act(async () => undefined)}>Check again</Go></div></>}
      {v?.fits && v.status && !["open", "passed"].includes(v.status) && <><p className="small flush">The group did not agree.{tally(v.tally)} You can change the terms, ask again, or cancel the deal.</p><div className="esc-actions">{ask}</div></>}
      {passed && deal.state === "proposed" && <p className="small flush">The vote passed. The group can pay once both sides have signed.</p>}
      {passed && deal.state === "accepted" && <><p className="small flush">The vote passed.{tally(v?.tally)}{wait ? " The arbiter has to accept the role before the group can pay." : ""}</p>
        <div className="esc-actions"><Ask primary disabled={wait} label="Pay from the group's wallet" title="Pay from the group's wallet?" yes={`Pay ${money(deal.total_minor, deal.currency)}`} onYes={() => act(() => escrow.fund(deal.id, v!.id), "Paid. Work can start.")}>
          <p className="flush"><strong>{money(deal.total_minor, deal.currency)}</strong> leaves the wallet of {group} now and is set aside for this deal. The seller gets it step by step, as you accept the work.</p></Ask></div></>}
    </Section>
  );
}
function tally(t?: Record<string, unknown>): string {
  const n = (k: string) => (typeof t?.[k] === "number" ? `${String(t[k])} ${k}` : "");
  const s = ["yes", "no", "abstain"].map(n).filter(Boolean).join(", ");
  return s ? ` So far: ${s}.` : "";
}

/** Bitcoin: the address, the exact amount, what has been seen, and coins left on a finished deal. */
function Deposit({ deal, act }: Part) {
  const [shown, setShown] = useState(false);
  const party = ["buyer", "seller", "arbiter"].includes(deal.your_role ?? "");
  const over = ["cancelled", "closed"].includes(deal.state);
  const d = deal.deposit;
  if (!party || !deal.address || !(deal.state === "accepted" || (over && deal.keys_fixed))) return null;
  const buyer = deal.your_role === "buyer";
  const wait = waitsForArbiter(deal.arbiter?.status);
  const open = deal.keys_fixed || shown;
  const seen = d ? <p className="small flush" role="status">Checked {formatAbsolute(d.checked_at)}: {d.seen_minor === 0 ? "nothing has arrived yet." : <><strong>{btc(d.seen_minor)}</strong> seen, <strong>{btc(d.confirmed_minor)}</strong> confirmed.{!over && d.seen_minor < deal.total_minor ? ` ${btc(deal.total_minor - d.seen_minor)} missing.` : !over && d.confirmed_minor < deal.total_minor ? " Waiting for the network to confirm it." : ""}</>}</p> : null;
  if (over) {
    return (
      <Section title="Coins left at the deal's address" glyph="deposit" note="If coins reached the address after the deal ended, or too many were sent, they can go back to the buyer. The buyer signs, with the seller or the arbiter.">
        {seen}
        <div className="esc-actions"><Go onGo={() => act(() => escrow.checkFunding(deal.id))}>Look for coins</Go>
          {!!d?.confirmed_minor && !(deal.spends ?? []).some((s) => s.status === "pending" && s.any_second_key) && <Go primary onGo={() => act(() => escrow.recoverDeposit(deal.id), "The return is ready to sign")}>Prepare their return</Go>}</div>
      </Section>
    );
  }
  if (!open) {
    if (!buyer) return null;
    return (
      <Section title={`Pay ${btc(deal.total_minor)}`} glyph="pay" note="From this moment the keys, the terms and the arbiter are fixed, because the address depends on them.">
        {wait && <p className="small flush">The arbiter has to accept the role first.</p>}
        <div className="esc-actions"><Go primary disabled={wait} onGo={() => act(async () => { await escrow.fund(deal.id); setShown(true); })}>Show the deposit address</Go></div>
      </Section>
    );
  }
  const uri = `bitcoin:${deal.address}?amount=${minorText(deal.total_minor, "BTC")}`;
  return (
    <Section title={buyer ? `Send ${btc(deal.total_minor)}` : "Deposit address"} glyph="pay">
      <div className="esc-pay">
        {buyer && <Qr text={uri} label={`QR code: pay ${btc(deal.total_minor)} to the deal's address`} />}
        <div className="stack">
          <p className="small flush">{buyer ? <>Send exactly <strong>{btc(deal.total_minor)}</strong> in one payment, on the <strong>{deal.network}</strong> network. Your wallet adds the network fee on top.</> : "The buyer pays here. Your key is one of the three."}</p>
          <code className="esc-code" data-testid="deposit-address">{deal.address}</code>
          <div className="esc-actions"><Copy text={deal.address} what="the address" />{buyer && <Copy text={minorText(deal.total_minor, "BTC")} what="the amount" />}</div>
          <p className="small muted flush">Compare the first and last characters in your wallet with this page before you send. A payment to a wrong address cannot be taken back.</p>
        </div>
      </div>
      {deal.descriptor && <details className="small"><summary>Watch the address in your own wallet</summary><p>This text (a descriptor) lets a wallet follow the address and check the three keys itself.</p><code className="esc-code">{deal.descriptor}</code><div className="esc-actions"><Copy text={deal.descriptor} what="the descriptor" /></div></details>}
      {seen}
      <div className="esc-actions"><Go primary={buyer} onGo={() => act(() => escrow.checkFunding(deal.id))}>Check for the deposit</Go></div>
    </Section>
  );
}

const COUNTRIES = ["AT", "AU", "BE", "BG", "CA", "CH", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GB", "GR", "HR", "HU", "IE", "IT", "JP", "LT", "LU", "LV", "MT", "NL", "NO", "NZ", "PL", "PT", "RO", "SE", "SG", "SI", "SK", "US"];

/** Card seller, before payment: open (or finish) the account at the payment partner that receives the money. */
export function SellerPayouts({ deal, act }: Part) {
  const [link, setLink] = useState<string | null>(null);
  const [country, setCountry] = useState("CA");
  if (deal.rail !== "card" || deal.buyer_group_id || deal.your_role !== "seller" || !["proposed", "accepted"].includes(deal.state)) return null;
  const names = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["en"], { type: "region" }) : null;
  const start = () => act(async () => {
    const here = window.location.href;
    setLink((await escrow.sellerAccount(deal.id, { country, return_url: here, refresh_url: here })).onboarding_url ?? null);
  });
  return (
    <Section title="Where you are paid" glyph="deposit" note="The buyer pays into your own account at the payment partner. The partner asks who you are and where to pay out; Agora does not see that.">
      <p className="small flush" role="status">{deal.payout_ready ? "Your payout account is connected to this deal." : "No payout account yet. The buyer cannot pay before you have one."}</p>
      {!link && !deal.payout_ready && <div className="field"><label htmlFor="esc-country">Your country</label>
        <Select id="esc-country" value={country} onChange={setCountry} options={COUNTRIES.map((c) => ({ value: c, label: names?.of(c) ?? c })).sort((a, b) => a.label.localeCompare(b.label))} /></div>}
      <div className="esc-actions">{link ? <PartnerPage href={link}>Continue at the payment partner</PartnerPage>
        : <Go primary={!deal.payout_ready} onGo={start}>{deal.payout_ready ? "Check or update the account" : "Set up payouts"}</Go>}</div>
    </Section>
  );
}
