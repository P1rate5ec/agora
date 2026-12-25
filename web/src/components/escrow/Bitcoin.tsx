"use client";
// Bitcoin only: each side's public key and payout address, and payments that need two signatures. Private keys never come
// near Agora: a payment is downloaded, signed in the member's own wallet, and sent back.
import { useId, useState, type FormEvent } from "react";
import { escrow, type Deal, type Spend } from "@/lib/api/escrow";
import { Copy, Go, Section, type Part } from "./parts";
import { btc, cap, PRE_FUNDING, roleWord } from "./words";

const hex = /^0[23][0-9a-fA-F]{64}$/;

export function KeyHelp() {
  return (
    <details className="small"><summary>Where do I find my public key?</summary>
      <p>In a wallet that supports shared (multi-signature) addresses, make a new key and copy its <strong>public</strong> key: 66 characters that begin with 02 or 03. In Bitcoin Core, make a new address and ask <code>getaddressinfo</code> for its <code>pubkey</code>.</p>
      <p>Never paste a private key or recovery words, here or anywhere else. Keep the wallet: without it you cannot sign for this deal.</p></details>
  );
}

export function KeyForm({ deal, act }: Part) {
  const id = useId();
  const [key, setKey] = useState("");
  const [address, setAddress] = useState("");
  const role = deal.your_role;
  if (deal.rail !== "crypto" || (role !== "buyer" && role !== "seller")) return null;
  const pre = PRE_FUNDING.includes(deal.state);
  const mine = deal.pubkeys?.[role];
  const waiting = (deal.spends ?? []).some((s) => s.status === "pending");
  const canKey = pre && !deal.keys_fixed;
  const haveAddress = !!(deal.your_payout_address ?? deal.payout_address_set?.[role]);
  if (!canKey && (deal.state === "closed" || waiting)) return null;
  const what = role === "buyer" ? "Refund address" : "Payout address";
  const badKey = !!key && !hex.test(key);
  async function save(e: FormEvent) {
    e.preventDefault();
    const ok = await act(() => (canKey && key ? escrow.setPubkey(deal.id, key, address || undefined) : escrow.setPayoutAddress(deal.id, address)), "Saved");
    if (ok) { setKey(""); setAddress(""); }
  }
  return (
    <Section title={canKey ? "Your wallet" : what} glyph="key" note={canKey ? "The money waits at an address made from three public keys: yours, the other side's and the arbiter's. Any payment needs two of them." : "Where your part of the money is paid to. You can change it while no payment waits for signatures."}>
      <form className="stack" aria-label="Your wallet key" onSubmit={save}>
        {canKey && <>
          {mine && <p role="status" className="small flush">Your key is registered: <code>{mine.slice(0, 10)}…{mine.slice(-6)}</code></p>}
          <div className="field"><label htmlFor={`${id}-k`}>Public key</label>
            <input id={`${id}-k`} type="text" autoComplete="off" spellCheck={false} required={!mine} value={key} aria-invalid={badKey || undefined} onChange={(e) => setKey(e.target.value.trim())} />
            {badKey && <span role="alert" className="small alert-error-text">A public key has 66 characters (0 to 9, a to f) and begins with 02 or 03.</span>}</div>
          <KeyHelp /></>}
        <div className="field"><label htmlFor={`${id}-a`}>{what}</label>
          <input id={`${id}-a`} type="text" autoComplete="off" spellCheck={false} required={!canKey} value={address} onChange={(e) => setAddress(e.target.value.trim())} />
          <span className="small muted">{deal.your_payout_address ? <>Now: <code className="esc-break">{deal.your_payout_address}</code></> : haveAddress ? "Saved." : "A normal receiving address of your own wallet, on the same network. It is needed before money goes in."}</span></div>
        <div className="esc-actions"><button className="btn btn-sm btn-primary" disabled={badKey || (!key && !address)}>{canKey && key ? (mine ? "Replace key" : "Register key") : "Save the address"}</button></div>
      </form>
      {canKey && <Keys deal={deal} />}
    </Section>
  );
}

function Keys({ deal }: { deal: Deal }) {
  return (
    <ul className="small flush" aria-label="Keys of this deal">
      {(["buyer", "seller", "arbiter"] as const).map((r) => <li key={r}>{cap(roleWord(r, deal.your_role))}: {deal.pubkeys?.[r] ? "key registered" : r === "arbiter" && !deal.arbiter ? "no arbiter named yet" : "key missing"}{r !== "arbiter" && deal.payout_address_set && !deal.payout_address_set[r] ? ", address missing" : ""}</li>)}
    </ul>
  );
}

const WHY: Record<string, string> = {
  release: "Payment for accepted work", check_release: "Payment after a passed check", timeout_release: "Payment after the review time ended",
  timeout_refund: "Refund after a missed date", mutual_split: "What both sides agreed", mutual_refund: "Refund both sides agreed",
  dispute_buyer_wins: "The dispute decision", dispute_seller_wins: "The dispute decision", deposit_refund: "Return of coins left at the address",
};

export function Spends({ deal, act }: Part) {
  const open = (deal.spends ?? []).filter((s) => s.status === "pending");
  if (deal.rail !== "crypto" || !open.length) return null;
  return <>{open.map((s) => <SpendCard key={s.psbt_id} deal={deal} act={act} s={s} />)}</>;
}

function SpendCard({ deal, act, s }: Part & { s: Spend }) {
  const id = useId();
  const [text, setText] = useState("");
  const me = deal.your_role ?? "";
  const signed = s.signed.includes(me);
  const may = s.needs.includes(me) || (!!s.any_second_key && ["buyer", "seller", "arbiter"].includes(me));
  const outs = s.summary?.outputs ?? {};
  const who: Record<string, string> = { buyer: "To the buyer", seller: "To the seller", agora_fee: "Agora's fee" };
  const steps = (deal.milestones ?? []).filter((m) => s.milestone_ids.includes(m.id)).map((m) => m.position + 1);
  async function download() {
    await act(async () => {
      const out = await escrow.spend(deal.id, s.psbt_id);
      const url = URL.createObjectURL(new Blob([out.psbt], { type: "text/plain" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `agora-${deal.id}.psbt.txt`;
      a.click();
      URL.revokeObjectURL(url);
    });
  }
  return (
    <Section title={WHY[s.outcome] ?? "Bitcoin payment"} glyph="promise" note={steps.length ? `For step ${steps.join(", ")}.` : undefined}>
      <dl className="esc-sum">
        {Object.entries(outs).map(([k, v]) => <div key={k}><dt>{who[k] ?? k}</dt><dd>{btc(v)}</dd></div>)}
        {!!s.summary?.miner_fee && <div><dt>Network fee (already taken off)</dt><dd>{btc(s.summary.miner_fee)}</dd></div>}
      </dl>
      <p className="small flush" role="status">Signed: {s.signed.length ? s.signed.map((r) => roleWord(r, me)).join(", ") : "nobody yet"}. {s.any_second_key ? "Needed: the buyer and one more key." : `Needed: ${s.needs.map((r) => roleWord(r, me)).join(" and ")}.`}</p>
      {may && !signed && (
        <>
          <ol className="small flush"><li>Download the payment.</li><li>Open it in your wallet, check the amounts above and sign it.</li><li>Upload or paste what your wallet gives back.</li></ol>
          <div className="esc-actions"><Go onGo={download}>Download the payment</Go>
            <label className="btn btn-sm" htmlFor={`${id}-f`}>Upload the signed file</label><input id={`${id}-f`} type="file" className="sr-only" accept=".txt,.psbt,text/plain" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText((await f.text()).trim()); }} /></div>
          <div className="field"><label htmlFor={`${id}-t`}>Signed payment (PSBT, base64)</label><textarea id={`${id}-t`} rows={3} spellCheck={false} value={text} onChange={(e) => setText(e.target.value.trim())} /></div>
          <div className="esc-actions"><Go primary disabled={!text} onGo={async () => { if (await act(() => escrow.signSpend(deal.id, s.psbt_id, text), "Your signature was added")) setText(""); }}>Send my signature</Go></div>
        </>
      )}
      {may && signed && <p className="small muted flush">You signed. The payment is sent to the network when the second signature is there.</p>}
      {!may && <p className="small muted flush">Your signature is not needed for this one.</p>}
      {may && <details className="small"><summary>The payment does not go through?</summary><p>If the network refused it or its fee became too low, prepare it again. The amounts stay the same and everyone signs once more.</p>
        <div className="esc-actions"><Go onGo={() => act(() => escrow.rebuildSpend(deal.id, s.psbt_id), "Prepared again")}>Prepare it again</Go><Copy text={s.psbt_id} what="the payment's id" /></div></details>}
    </Section>
  );
}
