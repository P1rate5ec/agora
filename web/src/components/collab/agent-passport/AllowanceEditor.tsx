"use client";
import { useState, type FormEvent } from "react";
import { requests } from "@/lib/api";
import { money, parseMoney, passport, type Allowance, type MyAgent, type SpendOptions } from "@/lib/api/passport";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Select, SwitchRow, toast } from "@/components/kit";
import { Problem, useAction } from "./parts";

const LIMITS = [["tx", "For one payment"], ["day", "For one day"], ["month", "For one month"]] as const;
type LimitKey = (typeof LIMITS)[number][0];
const asText = (minor: number | undefined) => (minor === undefined ? "" : (minor / 100).toFixed(2));

/** The same purpose in another currency: escrow purposes end in the currency they are for. */
export function inCurrency(purpose: string, currency: string): string {
  return purpose.replace(/^(escrow:[a-z_]+:)[A-Z]{3}$/, `$1${currency}`);
}

export function AllowanceEditor({ agent, onSaved }: { agent: MyAgent; onSaved: () => void }) {
  const options = useApi(() => passport.spendOptions(), []);
  return <Async state={options} skeleton="field">{(o) => <Form agent={agent} options={o} now={agent.allowance} onSaved={onSaved} />}</Async>;
}

function Form({ agent, options, now, onSaved }: { agent: MyAgent; options: SpendOptions; now: Allowance | null; onSaved: () => void }) {
  const people = useApi(() => requests.connections(), []);
  const [on, setOn] = useState(now?.enabled ?? true);
  const [currency, setCurrency] = useState(now?.currency ?? options.currencies[0]?.currency ?? "USD");
  const [text, setText] = useState<Record<LimitKey, string>>({ tx: asText(now?.per_tx_minor), day: asText(now?.per_day_minor), month: asText(now?.per_month_minor) });
  const [purposes, setPurposes] = useState<string[]>(now?.purposes ?? []);
  const [anyone, setAnyone] = useState(now ? now.counterparties === null : false);
  const [chosen, setChosen] = useState<string[]>(now?.counterparties ?? []);
  const act = useAction();
  const id = (k: string) => `al-${agent.agent_id}-${k}`;

  const listed = options.currencies.find((c) => c.currency === currency)?.purposes ?? [];
  const known = new Set(listed.map((p) => p.value));
  // Saved purposes this screen has no words for stay visible, so saving never drops one unseen.
  const extra = purposes.filter((p) => !known.has(p)).map((p) => ({ value: p, label: now?.purpose_labels[now.purposes.indexOf(p)] ?? p }));
  const names = new Map((people.data ?? []).map((c) => [c.user_id, c.display_name]));
  for (const p of now?.people ?? []) if (!names.has(p.user_id)) names.set(p.user_id, p.name);
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  function changeCurrency(next: string) {
    const allowed = new Set(options.currencies.find((c) => c.currency === next)?.purposes.map((p) => p.value));
    setPurposes((ps) => ps.map((p) => inCurrency(p, next)).filter((p) => allowed.has(p) || !p.startsWith("escrow:")));
    setCurrency(next);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const [tx, day, month] = LIMITS.map(([k]) => parseMoney(text[k]));
    if (tx == null || day == null || month == null) return act.setError("Write each limit as an amount, like 25 or 25.50.");
    if (tx > day || day > month) return act.setError("The limit for one payment cannot be above the one for a day, and the day cannot be above the month.");
    if (on && !purposes.length) return act.setError("Choose at least one thing it may pay for, or switch the allowance off.");
    if (on && !anyone && !chosen.length) return act.setError("Choose who it may pay, or allow anyone.");
    const ok = await act.run(() => passport.setAllowance(agent.agent_id, { per_tx_minor: tx, per_day_minor: day, per_month_minor: month, currency, purposes,
      counterparties: anyone ? null : chosen, enabled: on }));
    if (ok) {
      toast(on ? "Allowance saved" : "Allowance switched off");
      onSaved();
    }
  }

  return (
    <form className="stack" onSubmit={save} aria-label={`Allowance for ${agent.name}`} noValidate>
      <p className="small muted">Inside these limits {agent.name} can agree to a payment without asking. Everything else waits for your yes. These are test payments: no real money moves.</p>
      <SwitchRow id={id("on")} label="Allow spending inside the limits" hint="Off: it has to ask you every time." checked={on} onChange={(e) => setOn(e.target.checked)} />
      <div className="field"><label htmlFor={id("cur")}>Currency</label>
        <Select id={id("cur")} value={currency} onChange={changeCurrency} options={options.currencies.map((c) => ({ value: c.currency, label: c.currency }))} />
        <span className="hint">A payment in any other currency always asks you.</span></div>
      <fieldset><legend>The most it may spend</legend>
        <div className="row" style={{ alignItems: "flex-end" }}>
          {LIMITS.map(([k, label]) => (
            <div className="field" key={k} style={{ flex: "1 1 130px" }}><label htmlFor={id(k)}>{label} ({currency})</label>
              <input id={id(k)} type="text" inputMode="decimal" autoComplete="off" value={text[k]} placeholder="0.00" onChange={(e) => setText({ ...text, [k]: e.target.value })} /></div>
          ))}
        </div>
        <p className="small muted" style={{ marginTop: 8 }}>Days and months start at midnight UTC. Payments you approve yourself count too.</p>
      </fieldset>
      <fieldset><legend>What it may pay for</legend>
        {[...listed, ...extra].map((p) => (
          <label key={p.value} className="check" style={{ paddingBlock: 8 }}><input type="checkbox" checked={purposes.includes(p.value)} onChange={() => setPurposes(toggle(purposes, p.value))} /> {p.label}</label>
        ))}
      </fieldset>
      <fieldset><legend>Who it may pay</legend>
        <label className="check" style={{ paddingBlock: 8 }}><input type="radio" name={id("who")} checked={!anyone} onChange={() => setAnyone(false)} /> Only people I choose</label>
        <label className="check" style={{ paddingBlock: 8 }}><input type="radio" name={id("who")} checked={anyone} onChange={() => setAnyone(true)} /> Anyone on Agora</label>
        {!anyone && (
          <div role="group" aria-label="People it may pay" style={{ marginInlineStart: 28 }}>
            {people.error && <Problem text={`Could not load your connections: ${people.error}`} />}
            {people.loading && <p className="small muted">Loading your connections…</p>}
            {!people.loading && names.size === 0 && <p className="small muted">You have no connections yet. Connect with someone first, or allow anyone.</p>}
            {[...names].map(([uid, name]) => (
              <label key={uid} className="check" style={{ paddingBlock: 8 }}><input type="checkbox" checked={chosen.includes(uid)} onChange={() => setChosen(toggle(chosen, uid))} /> {name}</label>
            ))}
          </div>
        )}
      </fieldset>
      <Problem text={act.error} />
      <div><button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : "Save allowance"}</button></div>
    </form>
  );
}

export function AllowanceSummary({ a }: { a: Allowance | null }) {
  if (!a) return <p className="small muted">No allowance: it asks you before every payment.</p>;
  if (!a.enabled) return <p className="small muted">Allowance is off: it asks you before every payment.</p>;
  return (
    <p className="small">May spend up to {money(a.per_tx_minor, a.currency)} per payment. Left today: <strong>{money(a.left_today_minor, a.currency)}</strong> of {money(a.per_day_minor, a.currency)}.
      {" "}Left this month: <strong>{money(a.left_month_minor, a.currency)}</strong> of {money(a.per_month_minor, a.currency)}.</p>
  );
}
