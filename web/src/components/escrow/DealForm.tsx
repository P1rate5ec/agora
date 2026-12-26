"use client";
// A new deal: who buys, who delivers, how it is paid, the terms, and an arbiter. Saved as a draft only its writer sees.
import { useId, useState, type FormEvent } from "react";
import { account, groups } from "@/lib/api";
import { escrow, type Deal } from "@/lib/api/escrow";
import { useApi } from "@/lib/useApi";
import { SegmentedControl, Select } from "@/components/kit";
import { PersonPicker, type Picked } from "./PersonPicker";
import { TermsFields } from "./TermsFields";
import { blankTerms, problemsOf, toApi } from "./termsDraft";
import "@/styles/escrow.css";

export function DealForm({ onCreated, onCancel }: { onCreated: (d: Deal) => void; onCancel: () => void }) {
  const id = useId();
  const options = useApi(() => escrow.options().catch(() => undefined), []);
  const mine = useApi(() => groups.mine().catch(() => []), []);
  const me = useApi(() => account.me(), []);
  const [side, setSide] = useState("buyer");
  const [payer, setPayer] = useState("me");
  const [other, setOther] = useState<Picked | null>(null);
  const [arbiter, setArbiter] = useState<Picked | null>(null);
  const [rail, setRail] = useState<"card" | "crypto">("card");
  const [t, set] = useState(() => blankTerms());
  const [errs, setErrs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const admin = (mine.data ?? []).filter((g) => g.my_role === "admin");
  const group = side === "buyer" && payer !== "me" ? payer : undefined;
  const bitcoin = rail === "crypto" && !group;

  function pay(next: "card" | "crypto") {
    setRail(next);
    set({ ...t, currency: next === "crypto" ? "BTC" : "USD", total: "", steps: t.steps.map((s) => ({ ...s, amount: "" })) });
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    const wrong = [...(other ? [] : [side === "buyer" ? "Choose who does the work." : "Choose who pays."]), ...problemsOf(t, options.data?.max_deal_minor)];
    setErrs(wrong);
    if (wrong.length || !other || busy) return;
    setBusy(true);
    try {
      onCreated(await escrow.create({
        ...toApi(t), rail: bitcoin ? "crypto" : "card", ...(arbiter ? { arbiter_id: arbiter.id } : {}),
        ...(side === "buyer" ? { seller_id: other.id, ...(group ? { buyer_group_id: group } : {}) } : { seller_id: (me.data ?? (await account.me())).user_id, buyer_id: other.id }),
      }));
    } catch (x) {
      setErrs([x instanceof Error ? x.message : "The deal could not be saved. Try again."]);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" onSubmit={save} aria-label="New deal" noValidate>
      <h2 className="esc-h">New deal</h2>
      <p className="small muted flush">Write the terms, check them, then send them to the other side. Nothing is binding, and nobody pays, before both have signed.</p>
      <SegmentedControl label="Your side" value={side} onChange={(v) => { setSide(v); setPayer("me"); set({ ...t, transfer: false, titles: [], share: "" }); }} options={[{ value: "buyer", label: "I pay for work" }, { value: "seller", label: "I do the work" }]} />
      {side === "buyer" && admin.length > 0 && (
        <div className="field"><label htmlFor={`${id}-g`}>Who pays</label>
          <Select id={`${id}-g`} value={payer} onChange={(v) => { setPayer(v); if (v !== "me" && rail === "crypto") pay("card"); }} options={[{ value: "me", label: "I pay myself" }, ...admin.map((g) => ({ value: String(g.id), label: `My group ${g.name}, from its wallet` }))]} />
          {group && <span className="small muted">Your group votes on this deal before its wallet pays.</span>}</div>
      )}
      <PersonPicker label={side === "buyer" ? "Who does the work" : "Who pays"} value={other} onChange={setOther} exclude={[me.data?.user_id, arbiter?.id]} required />
      {!group && (
        <div className="field"><label htmlFor={`${id}-r`}>Payment</label>
          <Select id={`${id}-r`} value={rail} onChange={(v) => pay(v as "card" | "crypto")} options={[{ value: "card", label: "Card (payment on acceptance)" }, { value: "crypto", label: "Bitcoin (three keys, two must sign)" }]} />
          <span className="small muted">{bitcoin ? "The coins wait at an address that needs two of three signatures: buyer, seller, arbiter. Each uses their own wallet. Agora holds no key. You need an arbiter for this."
            : "The buyer pays by card into the seller's own account at the payment partner. It is paid out to the seller when the work is accepted."}</span></div>
      )}
      <TermsFields t={t} set={set} options={options.data} bitcoin={bitcoin} group={!!group} seller={side === "seller"} sellerId={me.data?.user_id} />
      <PersonPicker label={bitcoin ? "Arbiter" : "Arbiter (optional)"} value={arbiter} onChange={setArbiter} exclude={[me.data?.user_id, other?.id]}
        hint="Someone with no tie to either side who decides if you cannot agree. You can also choose one later, or let Agora draw three names." />
      {errs.length > 0 && <div role="alert" className="alert alert-error">{errs.length === 1 ? errs[0] : <ul className="flush">{errs.map((x) => <li key={x}>{x}</li>)}</ul>}</div>}
      <div className="esc-actions"><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save draft"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  );
}
