"use client";
// Add money to the group's wallet (or your own) without leaving the workspace: an amount, then the payment page.
import { useId, useState, type FormEvent } from "react";
import { workspaces } from "./api";
import { Panel, Problem, useAction } from "./Parts";
import { money, toMinor } from "./words";

const TEST_PAGE = "This Agora server has no real payment page: the payment was noted, but nothing can be paid here.";

export function AddMoney({ wsId, currency, missing }: { /** The workspace whose group wallet is meant; without it your own wallet. */ wsId?: string; currency: string; /** What is still needed, in hundredths. */ missing?: number }) {
  const id = useId();
  const suggest = missing && missing > 0 ? String((missing / 100).toFixed(2)) : "";
  const [typed, setTyped] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const { busy, error, run, setError } = useAction();
  const amount = typed ?? suggest;
  async function pay(ev: FormEvent) {
    ev.preventDefault();
    const minor = toMinor(amount);
    if (!minor) return setError("Give an amount, for example 5 or 7.50.");
    await run("pay", async () => {
      const walletId = wsId ? (await workspaces.costs(wsId)).wallet_id : (await workspaces.myWallet()).wallet_id;
      if (!walletId) throw new Error("This Agora server cannot take payments yet.");
      const { url } = await workspaces.payIn(walletId, minor);
      setSent(true);
      if (new URL(url).hostname.endsWith(".invalid")) throw new Error(TEST_PAGE);
      window.location.assign(url);
    });
  }
  return (
    <Panel title={wsId ? "Add money to the group wallet" : "Add money to your own wallet"}
      intro={wsId ? "Anyone in the group can. The money belongs to the group and pays for the server." : "Help for others and gifts are taken from here."}>
      <form className="row" aria-label={wsId ? "Add money to the group wallet" : "Add money to your own wallet"} onSubmit={pay}>
        <div className="field"><label htmlFor={`${id}-a`}>Amount ({currency})</label>
          <input id={`${id}-a`} className="ws-amount" inputMode="decimal" value={amount} onChange={(ev) => setTyped(ev.target.value)} /></div>
        <button className="btn btn-primary" disabled={!!busy}>{busy ? "Working…" : "Go to the payment page"}</button>
      </form>
      {missing !== undefined && missing > 0 && <p className="small muted">{money(missing, currency)} is missing for the next payment.</p>}
      <Problem text={error} />
      {sent && !error && <p role="status" className="small">Opening the payment page. Come back here when you have paid.</p>}
      <p className="small muted">Payments are test payments for now: no real money moves. The balance changes once the payment is confirmed.</p>
    </Panel>
  );
}
