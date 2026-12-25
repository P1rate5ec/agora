"use client";
import { useId, useState } from "react";
import { groups } from "@/lib/api/groups";
import { outsideTesters, type ProgrammeDetail, type Severity, type TesterOptions } from "@/lib/api/outsidetesters";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit";
import { PeoplePicker, SendForm, TextField, toMinor } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { domainLabel, SEVERITIES, SEVERITY } from "./words";

export const LEFT_OUT = "Some people are not listed because they are not independent of your group: they are connected to you, share a group or wrote a paper with a member.";

export function NewProgramme({ onCreated }: { onCreated: (p: ProgrammeDetail) => void }) {
  const state = useApi(async () => {
    const [options, all] = await Promise.all([outsideTesters.options(), groups.mine()]);
    return { options, mine: all.filter((g) => g.my_role === "admin") };
  }, []);
  return (
    <Async state={state} skeleton="card" skeletonCount={2} empty={(d) => d.mine.length === 0}
      emptyState={<EmptyState k="outside" title="You need a group first" text="A programme belongs to a group that you run. Ask an admin of your group to start it, or create a group." actions={[{ label: "My groups", href: "/chats" }]} />}>
      {(d) => <Form o={d.options} mine={d.mine} onCreated={onCreated} />}
    </Async>
  );
}

function days(v: string, lo: number, hi: number, what: string): number {
  const n = Number(v);
  if (!Number.isInteger(n) || n < lo || n > hi) throw new Error(`${what} must be a whole number from ${lo} to ${hi}.`);
  return n;
}

function Form({ o, mine, onCreated }: { o: TesterOptions; mine: { id: string; name: string }[]; onCreated: (p: ProgrammeDetail) => void }) {
  const id = useId();
  const [group, setGroup] = useState(mine[0]!.id);
  const [t, setT] = useState({ title: "", model_label: "", field: "", scope: "", rules: "", finding_definition: "", triage: "14", disclose: "90" });
  const [domain, setDomain] = useState(o.domains[0] ?? "");
  const [bounty, setBounty] = useState<Record<Severity, string>>({ low: "", medium: "", high: "", critical: "" });
  const [currency, setCurrency] = useState("USD");
  const [arbiter, setArbiter] = useState<{ user_id: string; display_name: string } | null>(null);
  const up = (k: keyof typeof t) => (v: string) => setT((x) => ({ ...x, [k]: v }));
  async function send() {
    if (!arbiter) throw new Error("Choose an arbiter.");
    const table: Partial<Record<Severity, number>> = {};
    if (o.paid_available) for (const s of SEVERITIES) {
      const m = toMinor(bounty[s]);
      if (m === null) throw new Error("Write each bounty as a number, for example 120 or 99.50.");
      if (m) table[s] = m;
    }
    onCreated(await outsideTesters.create({ owner_group_id: group, title: t.title.trim(), model_label: t.model_label.trim(), domain, field: t.field.trim(), scope: t.scope.trim(),
      rules: t.rules.trim(), finding_definition: t.finding_definition.trim(), bounty_table: table, currency, arbiter_id: arbiter.user_id,
      triage_days: days(t.triage, 3, 60, "The time to answer"), disclosure_days: days(t.disclose, 7, 365, "The time until findings become public") }));
  }
  return (
    <SendForm label="New programme" submit="Create the programme" busyLabel="Creating…" done="The programme is created. The arbiter was asked." onSend={send}>
      <h2 style={{ margin: 0 }}>The system</h2>
      <div className="field"><label htmlFor={`${id}-g`}>Your group</label>
        <Select id={`${id}-g`} value={group} onChange={(g) => { setGroup(g); setArbiter(null); }} options={mine.map((g) => ({ value: g.id, label: g.name }))} /></div>
      <TextField label="Title" value={t.title} onChange={up("title")} max={200} placeholder="Unit mistakes in our rainfall calculator" />
      <TextField label="Name and version of the system" value={t.model_label} onChange={up("model_label")} max={200} placeholder="rain-calc 2" />
      <div className="field"><label htmlFor={`${id}-d`}>What is tested</label>
        <Select id={`${id}-d`} value={domain} onChange={setDomain} options={o.domains.map((d) => ({ value: d, label: domainLabel(d) }))} aria-describedby={`${id}-dh`} />
        <p id={`${id}-dh`} className="hint">Testing for dangerous abilities is not allowed on Agora, whatever the rules of a programme say.</p></div>
      <TextField label="Field testers must know" value={t.field} onChange={up("field")} max={80} placeholder="Hydrology" hint="Testers need published work or verified skills in this field." />
      <h2 style={{ margin: "8px 0 0" }}>The rules</h2>
      <TextField label="What testers may try" value={t.scope} onChange={up("scope")} rows={3} max={8000} />
      <TextField label="What counts as a finding" value={t.finding_definition} onChange={up("finding_definition")} rows={3} max={4000} hint="The arbiter uses this when you and a tester disagree." />
      <TextField label="Rules" value={t.rules} onChange={up("rules")} rows={3} max={8000} />
      <div className={css.grid}>
        <TextField label="Days to answer a finding" value={t.triage} onChange={up("triage")} inputMode="numeric" />
        <TextField label="Days until findings are public" value={t.disclose} onChange={up("disclose")} inputMode="numeric" />
      </div>
      <p className="muted small">After the second date the title of an unanswered or accepted finding becomes public, and the tester may publish the details, also when you did not answer.</p>
      <h2 style={{ margin: "8px 0 0" }}>Bounties</h2>
      {o.paid_available ? <>
        <p className="muted">What an accepted finding earns. Leave everything empty for an unpaid programme.</p>
        <div className={`${css.grid} ${css.grid4}`}>{SEVERITIES.map((s) => <TextField key={s} label={SEVERITY[s]} value={bounty[s]} onChange={(v) => setBounty((b) => ({ ...b, [s]: v }))} required={false} inputMode="decimal" />)}</div>
        <div className="field" style={{ maxWidth: 160 }}><label htmlFor={`${id}-c`}>Currency</label><Select id={`${id}-c`} value={currency} onChange={setCurrency} options={o.currencies.map((c) => ({ value: c, label: c }))} /></div>
      </> : <p className="notice" role="note">Programmes are unpaid for now: payments are not switched on here.</p>}
      <h2 style={{ margin: "8px 0 0" }}>The arbiter</h2>
      <p className="muted">An independent person who decides when you and a tester disagree. The programme opens when they accept.</p>
      <PeoplePicker keyName={group} search={(q) => outsideTesters.arbiterCandidates(group, q)} searchLabel="Find an arbiter" pickLabel="Choose" picked={arbiter?.user_id ?? null} onPick={setArbiter} leftOut={LEFT_OUT} />
      {arbiter && <p role="status">{arbiter.display_name} will be asked.</p>}
    </SendForm>
  );
}
