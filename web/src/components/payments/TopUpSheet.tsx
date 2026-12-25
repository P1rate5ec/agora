"use client";
import { useId, useState } from "react";
import { payments, type PayConfig, type PayMethod, type Wallet } from "@/lib/api/payments";
import { exponentOf, moneyText, parseAmount } from "@/lib/money";
import { BottomSheet, SegmentedControl } from "@/components/kit";
import { Problem, useAction, useOpenCheckout } from "./bits";
import s from "./payments.module.css";

const PRESETS = [10, 25, 50, 100];
export const METHOD_LABEL: Record<PayMethod, string> = { card: "Card", crypto: "Crypto" };

/** How to pay, when the server offers more than one way; the label under it says whether that way is real. */
export function MethodChoice({ config, value, onChange }: { config: PayConfig; value: PayMethod; onChange: (m: PayMethod) => void }) {
  const open = config.methods.filter((m) => m.available);
  const chosen = open.find((m) => m.id === value);
  return (
    <>
      {open.length > 1 && <SegmentedControl label="Pay with" value={value} onChange={(v) => onChange(v as PayMethod)} options={open.map((m) => ({ value: m.id, label: METHOD_LABEL[m.id] }))} />}
      {chosen?.mode_text && <p className="notice" style={{ margin: 0 }}>{chosen.mode_text}</p>}
    </>
  );
}
export const firstMethod = (c: PayConfig): PayMethod => c.methods.find((m) => m.available)?.id ?? "card";

/** Choose an amount, see what happens next, then leave for the payment page. Nothing is charged by this sheet. */
export function TopUpSheet({ open, onClose, wallet, config, title = "Add money", into }: {
  open: boolean; onClose: () => void; wallet: Pick<Wallet, "wallet_id" | "currency">; config: PayConfig; title?: string; into: string;
}) {
  const id = useId();
  const cur = wallet.currency;
  const unit = 10 ** exponentOf(cur);
  const info = config.currencies.find((c) => c.code === cur);
  const min = info?.min_topup_minor ?? 50, max = config.max_topup_minor;
  const presets = exponentOf(cur) === 2 ? PRESETS.map((x) => x * unit) : [];
  const [picked, setPicked] = useState<number | null>(presets[1] ?? null);
  const [text, setText] = useState("");
  const [method, setMethod] = useState<PayMethod>(() => firstMethod(config));
  const { busy, err, run } = useAction();
  const go = useOpenCheckout();

  const amount = text.trim() ? parseAmount(text, cur) : picked;
  const problem = !text.trim() ? null
    : amount === null ? `Write an amount such as ${exponentOf(cur) ? "12.50" : "1200"}.`
    : amount < min ? `The smallest top-up is ${moneyText(min, cur)}.`
    : amount > max ? `The largest single top-up is ${moneyText(max, cur)}.` : null;
  const ready = amount !== null && !problem;

  return (
    <BottomSheet open={open} onClose={onClose} title={title} description={`Into ${into}.`}
      footer={<button type="button" className="btn btn-primary" style={{ width: "100%" }} disabled={!ready || busy}
        onClick={() => run(async () => { go((await payments.topUp(wallet.wallet_id, amount!, method)).url); })}>
        {busy ? "Opening the payment page…" : ready ? `Continue with ${moneyText(amount, cur)}` : "Continue"}
      </button>}>
      <div className="stack">
        {presets.length > 0 && (
          <div role="group" aria-label={`Amount in ${cur}`} className={s.presets}>
            {presets.map((x) => <button key={x} type="button" className={s.preset} aria-pressed={!text.trim() && picked === x} onClick={() => { setPicked(x); setText(""); }}>{moneyText(x, cur)}</button>)}
          </div>
        )}
        <div className="field">
          <label htmlFor={id}>{presets.length ? "Or another amount" : "Amount"} ({cur})</label>
          <input id={id} type="text" inputMode="decimal" autoComplete="off" value={text} placeholder={exponentOf(cur) ? "0.00" : "0"} onChange={(e) => setText(e.target.value)}
            aria-describedby={`${id}-h`} aria-invalid={!!problem} />
          <span id={`${id}-h`} className={problem ? "alert-error-text small" : "hint"} aria-live="polite">{problem ?? `From ${moneyText(min, cur)} to ${moneyText(max, cur)}.`}</span>
        </div>
        <MethodChoice config={config} value={method} onChange={setMethod} />
        <div>
          <p className={s.label}>What happens next</p>
          <ol className={s.next}>
            <li>The payment page opens. Agora never sees your card number.</li>
            <li>You pay there, or go back: nothing is charged until you confirm.</li>
            <li>The money appears on the statement, usually within a minute.</li>
          </ol>
        </div>
        <Problem text={err} />
      </div>
    </BottomSheet>
  );
}
