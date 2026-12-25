"use client";
import { useId, useState } from "react";
import { payments, type PayConfig, type Wallet } from "@/lib/api/payments";
import { moneyText, parseAmount, plainAmount } from "@/lib/money";
import { formatDay } from "@/lib/format";
import { BottomSheet, Select, SwitchRow, toast } from "@/components/kit";
import { canPay, Problem, useAction } from "./bits";
import { TopUpSheet } from "./TopUpSheet";
import s from "./payments.module.css";

export const isLow = (w: Wallet) => w.balance_minor < 0 || w.low_since !== null || (w.low_threshold_minor > 0 && w.balance_minor < w.low_threshold_minor);

/** One owner's wallets: a balance per currency, the low-balance warning, and the way to add money. */
export function WalletPanel({ wallets, wallet, onPick, name, whose, canManage, archived = false, config, open, onReload }: {
  wallets: Wallet[]; wallet: Wallet; onPick: (currency: string) => void; name: string; whose: string; canManage: boolean; archived?: boolean; config: PayConfig;
  /** Makes the wallet of another currency. */
  open: (currency: string) => Promise<Wallet>; onReload: () => void;
}) {
  const id = useId();
  const [sheet, setSheet] = useState<"topup" | "warn" | null>(null);
  const { busy, err, run } = useAction();
  const others = config.currencies.filter((c) => c.offered && !wallets.some((w) => w.currency === c.code));
  const w = wallet;
  return (
    <section className={`card stack ${s.card}`} aria-label={name}>
      <div className={s.head}>
        <div>
          <p className={s.label}>{name}</p>
          <p className={`${s.balance}${w.balance_minor < 0 ? ` ${s.below}` : ""}`}>{moneyText(w.balance_minor, w.currency)}</p>
        </div>
        {(wallets.length > 1 || (canManage && others.length > 0)) && (
          <div className="field" style={{ minWidth: 150 }}>
            <label htmlFor={id}>Currency</label>
            <Select id={id} value={w.currency} disabled={busy}
              onChange={(c) => (wallets.some((x) => x.currency === c) ? onPick(c) : void run(async () => { await open(c); onPick(c); onReload(); }))}
              options={[...wallets.map((x) => ({ value: x.currency, label: `${x.currency} · ${plainAmount(x.balance_minor, x.currency)}`, text: x.currency })), ...(canManage ? others.map((c) => ({ value: c.code, label: `${c.code} · open a wallet`, text: c.code })) : [])]} />
          </div>
        )}
      </div>
      {w.balance_minor < 0
        ? <p className="alert alert-error" role="note" style={{ margin: 0 }}>The balance is below zero because a payment was taken back after the money was spent. Nothing can be paid from here until money is added.</p>
        : isLow(w) && <p className={`alert alert-warning ${s.warn}`} role="note" style={{ margin: 0 }}><strong>Running low.</strong> The balance is under {moneyText(w.low_threshold_minor, w.currency)}{w.low_since ? ` since ${formatDay(w.low_since)}` : ""}. Add money within {w.grace_days} days of that day, or things this wallet pays for may stop.</p>}
      <div className={s.acts}>
        {!archived && <button type="button" className="btn btn-primary" disabled={!canPay(config)} onClick={() => setSheet("topup")}>Add money</button>}
        {canManage && <button type="button" className="btn" onClick={() => setSheet("warn")}>{w.low_threshold_minor > 0 ? `Warning under ${moneyText(w.low_threshold_minor, w.currency)}` : "Warn me when it runs low"}</button>}
      </div>
      <Problem text={err} />
      {config.notice && <p className="small muted" style={{ margin: 0 }}>{config.notice}</p>}
      {sheet === "topup" && <TopUpSheet open onClose={() => setSheet(null)} wallet={w} config={config} into={whose} />}
      {sheet === "warn" && <WarnSheet wallet={w} onClose={() => setSheet(null)} onSaved={() => { setSheet(null); onReload(); }} />}
    </section>
  );
}

function WarnSheet({ wallet: w, onClose, onSaved }: { wallet: Wallet; onClose: () => void; onSaved: () => void }) {
  const id = useId();
  const [on, setOn] = useState(true);
  const [text, setText] = useState(w.low_threshold_minor > 0 ? plainAmount(w.low_threshold_minor, w.currency) : "");
  const [days, setDays] = useState(String(w.grace_days || 7));
  const { busy, err, run } = useAction();
  const amount = parseAmount(text, w.currency);
  const bad = text.trim() !== "" && !amount;
  return (
    <BottomSheet open onClose={onClose} title="Low balance warning" description="A notice on Agora when the balance falls under an amount you choose."
      footer={<button type="button" className="btn btn-primary" style={{ width: "100%" }} disabled={busy || (on && !amount)}
        onClick={() => run(async () => { await payments.lowBalance(w.wallet_id, on ? amount! : 0, Number(days)); toast(on ? "Saved. You will be told when it runs low." : "The warning is off."); onSaved(); })}>{busy ? "Saving…" : "Save"}</button>}>
      <div className="stack">
        <SwitchRow label="Warn when the balance is low" checked={on} onChange={(e) => setOn(e.target.checked)} />
        {on && <>
          <div className="field"><label htmlFor={`${id}-a`}>Warn under ({w.currency})</label><input id={`${id}-a`} type="text" inputMode="decimal" autoComplete="off" value={text} aria-invalid={bad} placeholder="20.00" onChange={(e) => setText(e.target.value)} />{bad && <span className="small alert-error-text" role="alert">Write an amount such as 20.00.</span>}</div>
          <div className="field"><label htmlFor={`${id}-d`}>Time to add money after the warning</label><Select id={`${id}-d`} value={days} onChange={setDays} options={[...new Set(["3", "7", "14", "30", String(w.grace_days || 7)])].sort((a, b) => Number(a) - Number(b)).map((d) => ({ value: d, label: `${d} days` }))} /></div>
        </>}
        <Problem text={err} />
      </div>
    </BottomSheet>
  );
}
