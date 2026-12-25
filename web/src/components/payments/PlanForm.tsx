"use client";
import { useEffect, useId, useState, type FormEvent } from "react";
import { isProposed, payments, type PayConfig, type Plan, type PlanIn, type Proposed, type SplitMode } from "@/lib/api/payments";
import { allocate, exponentOf, moneyText, parseAmount, plainAmount } from "@/lib/money";
import { useApi } from "@/lib/useApi";
import { SegmentedControl, Select } from "@/components/kit";
import { dayText, Problem, useAction, type People } from "./bits";
import s from "./payments.module.css";

const FULL = 10_000;
const pct = (bps: number) => (bps / 100).toFixed(2).replace(/\.?0+$/, "");
/** "33.33" (percent) as hundredths of a percent; empty counts as nothing; null is not a number. */
export function parsePercent(text: string): number | null {
  return text.trim() === "" ? 0 : parseAmount(text.replace("%", ""), "USD");
}
const HOW: Record<SplitMode, string> = {
  equal: "Everyone in the group pays the same. Someone who joins pays from the next month on.",
  single: "One person pays the whole amount.",
  custom: "You choose each person's part. The parts must add up to 100%.",
};

/** Create or change a split plan. The amounts per person come from the server, so they are exactly what will be asked for. */
export function PlanForm({ groupId, people, config, plan, needsVote, currency: startCurrency = "USD", onDone, onCancel }: {
  groupId: string; people: People; config: PayConfig; plan?: Plan; needsVote: boolean; currency?: string;
  onDone: (r: Plan | Proposed) => void; onCancel: () => void;
}) {
  const id = useId();
  const [name, setName] = useState(plan?.name ?? "");
  const [currency, setCurrency] = useState(plan?.currency ?? startCurrency);
  const [amountText, setAmountText] = useState(plan ? plainAmount(plan.monthly_amount_minor, plan.currency) : "");
  const [mode, setMode] = useState<SplitMode>(plan?.mode ?? "equal");
  const [payer, setPayer] = useState(plan?.payer_user_id && people.list.some((p) => p.id === plan.payer_user_id) ? plan.payer_user_id : "");
  const [parts, setParts] = useState<Record<string, string>>(() => Object.fromEntries(people.list.map((p) => [p.id, plan?.shares_bps[p.id] ? pct(plan.shares_bps[p.id]!) : ""])));
  const { busy, err, run } = useAction();

  const amount = parseAmount(amountText, currency);
  const amountBad = amountText.trim() !== "" && (amount === null || amount === 0);
  const bps = Object.fromEntries(people.list.map((p) => [p.id, parsePercent(parts[p.id] ?? "")]));
  const partsBad = Object.values(bps).some((v) => v === null);
  const total = Object.values(bps).reduce<number>((a, b) => a + (b ?? 0), 0);
  const splitOk = mode === "equal" || (mode === "single" ? !!payer : !partsBad && total === FULL);
  const body: PlanIn | null = amount && splitOk ? {
    name: name.trim() || "Monthly contribution", mode, monthly_amount_minor: amount, currency,
    payer_user_id: mode === "single" ? payer : null,
    shares_bps: mode === "custom" ? Object.fromEntries(Object.entries(bps).filter(([, v]) => v! > 0)) as Record<string, number> : null,
  } : null;

  // Ask for the preview once typing pauses; the name does not change it.
  const key = body ? JSON.stringify({ ...body, name: "" }) : "";
  const [asked, setAsked] = useState("");
  useEffect(() => { const t = setTimeout(() => setAsked(key), 250); return () => clearTimeout(t); }, [key]);
  const preview = useApi(() => (asked ? payments.previewPlan(groupId, { ...(JSON.parse(asked) as PlanIn), name: "Preview" }) : Promise.resolve(null)), [groupId, asked]);
  const shown = asked === key ? preview.data : null;

  const even = () => {
    const v = allocate(FULL, people.list.map(() => 1));
    setParts(Object.fromEntries(people.list.map((p, i) => [p.id, pct(v[i]!)])));
  };
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!body) return;
    void run(async () => {
      const { name: called, mode, monthly_amount_minor, payer_user_id, shares_bps } = body; // a plan keeps its currency
      const out = plan ? await payments.changePlan(plan.plan_id, { name: called, mode, monthly_amount_minor, payer_user_id, shares_bps }) : await payments.createPlan(groupId, body);
      onDone(isProposed(out) ? out : (out as Plan));
    });
  }
  const offered = config.currencies.filter((c) => c.offered || c.code === currency);
  return (
    <form className={`card stack ${s.card}`} onSubmit={submit} aria-label={plan ? `Change ${plan.name}` : "New split plan"} noValidate>
      <h2 style={{ margin: 0 }}>{plan ? `Change “${plan.name}”` : "New split plan"}</h2>
      <div className="field"><label htmlFor={`${id}-n`}>What it is for</label><input id={`${id}-n`} type="text" maxLength={200} value={name} placeholder="Shared workspace" onChange={(e) => setName(e.target.value)} /></div>
      <div className={s.filters}>
        <div className="field"><label htmlFor={`${id}-a`}>Total each month ({currency})</label>
          <input id={`${id}-a`} type="text" inputMode="decimal" autoComplete="off" value={amountText} aria-invalid={amountBad} aria-describedby={`${id}-ah`} placeholder={exponentOf(currency) ? "45.00" : "4500"} onChange={(e) => setAmountText(e.target.value)} />
          <span id={`${id}-ah`} className={amountBad ? "small alert-error-text" : "hint"}>{amountBad ? "Write an amount such as 45.00." : "For the whole group, not per person."}</span></div>
        {!plan && <div className="field"><label htmlFor={`${id}-c`}>Currency</label><Select id={`${id}-c`} value={currency} onChange={setCurrency} options={offered.map((c) => ({ value: c.code, label: c.code }))} /></div>}
      </div>
      <SegmentedControl label="How it is shared" value={mode} onChange={(v) => setMode(v as SplitMode)} options={[{ value: "equal", label: "Equal" }, { value: "single", label: "One payer" }, { value: "custom", label: "Custom" }]} />
      <p className="small muted" style={{ margin: 0 }}>{HOW[mode]}</p>
      {mode === "single" && <div className="field"><label htmlFor={`${id}-p`}>Who pays</label>
        <Select id={`${id}-p`} value={payer} onChange={setPayer} placeholder="Choose a member" options={people.list.map((p) => ({ value: p.id, label: p.id === people.me ? `${p.name} (you)` : p.name }))} /></div>}
      {mode === "custom" && (
        <fieldset className={s.shares} aria-describedby={`${id}-t`}>
          <legend className={s.label}>Each person&rsquo;s part</legend>
          {people.list.map((p) => (
            <div key={p.id} className={s.shareRow}>
              <span>{p.name}{p.id === people.me ? " (you)" : ""}</span>
              <span className={s.pct}><input type="text" inputMode="decimal" autoComplete="off" aria-label={`Part of ${p.name}, in percent`} aria-invalid={bps[p.id] === null} value={parts[p.id] ?? ""} placeholder="0" onChange={(e) => setParts((c) => ({ ...c, [p.id]: e.target.value }))} /><span aria-hidden="true">%</span></span>
              <span className={s.num}>{shown ? moneyText(shown.amounts[p.id] ?? 0, currency) : "–"}</span>
            </div>
          ))}
          <div className={s.total} id={`${id}-t`} role="status">
            <span className={total === FULL && !partsBad ? undefined : s.off}>{partsBad ? "One part is not a number with at most two decimals." : total === FULL ? "Total 100%" : total < FULL ? `Total ${pct(total)}%: ${pct(FULL - total)}% still to share out` : `Total ${pct(total)}%: ${pct(total - FULL)}% too much`}</span>
            <button type="button" className="btn btn-sm btn-ghost" onClick={even}>Start from equal parts</button>
          </div>
        </fieldset>
      )}
      {body && preview.error && asked === key && <Problem text={preview.error} />}
      {shown && (
        <section className="stack" aria-label="What each person pays">
          <p className={s.label}>What each person pays</p>
          {mode !== "custom" && <ul className={s.rows}>{Object.entries(shown.amounts).map(([u, a]) => <li key={u} className={s.row}><span className={s.what}>{people.name(u)}</span><span className={s.num}>{moneyText(a, shown.currency)}</span></li>)}</ul>}
          <p className="small muted" style={{ margin: 0 }}>Together {moneyText(shown.total_minor, shown.currency)} a month. {plan ? "Shares already asked for keep their amount; the change counts from the next month." : `First asked for on ${dayText(shown.next_charge_date)}, then on the 1st of each month.`} Nobody is charged automatically: each person gets a reminder and pays it themselves.</p>
          {shown.below_minimum.length > 0 && <p className="small" style={{ margin: 0 }}>A part under {moneyText(shown.min_payment_minor, shown.currency)} is rounded up to that when it is paid by card. The difference stays in the group&rsquo;s wallet.</p>}
        </section>
      )}
      {needsVote && <p className="notice" style={{ margin: 0 }}>Your group&rsquo;s charter puts money to a vote. This opens a proposal; nothing changes until the group agrees.</p>}
      <Problem text={err} />
      <div className={s.acts}>
        <button type="submit" className="btn btn-primary" disabled={!shown || busy}>{busy ? "Saving…" : needsVote ? "Propose it to the group" : plan ? "Save the change" : "Start this plan"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>{plan ? "Keep it as it is" : "Not now"}</button>
      </div>
    </form>
  );
}
