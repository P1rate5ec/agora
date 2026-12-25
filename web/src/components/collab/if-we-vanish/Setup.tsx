"use client";
import { useRef, useState } from "react";
import { Select, toast } from "@/components/kit";
import { Async } from "@/components/ui";
import { groups } from "@/lib/api/groups";
import { ifwevanish, type Deposit, type DepositBody, type Person } from "@/lib/api/ifwevanish";
import { useApi } from "@/lib/useApi";
import { AgentsPicker, agentsProblem, NO_AGENTS, protect, type Agents } from "./AgentsPicker";
import { MaterialPicker, materialBody, materialProblem, type Material } from "./MaterialPicker";
import { Field, NumberField, PersonSelect, Problem, useAct } from "./parts";
import { DAY, day, plural } from "./words";

const STEPS = ["What", "Who receives it", "Release agents", "Timing"] as const;
export interface RecipientRow { user_id: string; licence_ref: string; until: string }
export const recipientBody = (r: RecipientRow) => ({ user_id: r.user_id, ...(r.licence_ref.trim() ? { licence_ref: r.licence_ref.trim() } : {}),
  ...(r.until ? { active_until: new Date(`${r.until}T23:59:59`).toISOString() } : {}) });
const inRange = (n: number, lo: number, hi: number) => Number.isInteger(n) && n >= lo && n <= hi;

export function daysProblem(beat: number, wait: number): string | null {
  if (!inRange(beat, 7, 365)) return "The check-in period must be 7 to 365 days.";
  if (!inRange(wait, 7, 90)) return "The waiting period must be 7 to 90 days.";
  return null;
}

/** Guided set-up in four steps. Everything is encrypted here before anything is sent. */
export function Setup({ onDone, onCancel }: { onDone: (d: Deposit) => void; onCancel: () => void }) {
  const [step, setStep] = useState(0);
  const [ref] = useState(() => crypto.randomUUID());  // sending the form twice makes one deposit
  const [title, setTitle] = useState("");
  const [groupId, setGroupId] = useState("");
  const [material, setMaterial] = useState<Material | null>(null);
  const [rows, setRows] = useState<RecipientRow[]>([{ user_id: "", licence_ref: "", until: "" }]);
  const [agents, setAgents] = useState<Agents>(NO_AGENTS);
  const [arbiter, setArbiter] = useState("");
  const [beat, setBeat] = useState(30);
  const [wait, setWait] = useState(14);
  const mine = useApi(() => groups.mine(), []);
  const people = useApi(() => ifwevanish.people(groupId), [groupId]);
  const { busy, err, act, setErr } = useAct();
  const head = useRef<HTMLHeadingElement>(null);
  const list = people.data ?? [];
  const admin = (mine.data ?? []).filter((g) => g.my_role === "admin");
  const recipients = rows.filter((r) => r.user_id);
  const ids = recipients.map((r) => r.user_id);
  const depositor = admin.find((g) => g.id === groupId)?.name ?? "you";

  function problem(i: number): string | null {
    if (i === 0) return title.trim() ? materialProblem(material) : "Give the deposit a title.";
    if (i === 1) return ids.length ? null : "Choose at least one person who would receive it.";
    if (i === 2) return agentsProblem(agents, ids);
    return daysProblem(beat, wait);
  }
  function go(to: number) {
    const bad = to > step ? problem(step) : null;
    setErr(bad);
    if (bad) return;
    setStep(to);
    head.current?.focus();  // a new step starts at its top, for eyes and screen readers
    head.current?.scrollIntoView?.({ block: "center" });
  }
  function chooseGroup(id: string) {
    setGroupId(id);  // who may be named depends on the group: start those choices again
    setRows([{ user_id: "", licence_ref: "", until: "" }]);
    setAgents(NO_AGENTS);
    setArbiter("");
  }
  async function send() {
    const bad = STEPS.map((_, i) => problem(i)).find(Boolean);
    if (bad) return setErr(bad);
    const made = await act(async () => {
      const body: DepositBody = {
        title: title.trim(), client_ref: ref, heartbeat_days: beat, challenge_days: wait, beneficiaries: recipients.map(recipientBody),
        ...(groupId ? { group_id: groupId } : {}), ...(arbiter ? { arbiter_id: arbiter } : {}),
        ...(await materialBody(material!)), ...(await protect(agents, material!.sealed.keyB64)),
      };
      return ifwevanish.create(body);
    });
    if (made) { toast("Deposit made. Everyone you named was told."); onDone(made); }
  }

  return (
    <form className="card stack" aria-label="New deposit" noValidate onSubmit={(e) => { e.preventDefault(); if (step < 3) go(step + 1); else void send(); }}>
      <div>
        <p className="small muted" style={{ margin: 0 }}>Step {step + 1} of {STEPS.length}</p>
        <h2 ref={head} tabIndex={-1} style={{ margin: 0 }}>{STEPS[step]}</h2>
      </div>
      {step === 0 && (
        <>
          <Field label="Title" hint="The people you name see this title. Keep secrets out of it.">
            {(p) => <input {...p} required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
          </Field>
          <Field label="Whose deposit is it?" hint={groupId ? "Anyone in the group can check in. Its admins manage the deposit." : "Only you can check in. For a group, any member can: that is safer."}>
            {(p) => <Select {...p} value={groupId} onChange={chooseGroup} options={[{ value: "", label: "Just me" }, ...admin.map((g) => ({ value: g.id, label: g.name }))]} />}
          </Field>
          {mine.error && <Problem text={`Could not load your groups: ${mine.error}`} />}
          <MaterialPicker value={material} onChange={setMaterial} />
        </>
      )}
      {step > 0 && step < 3 && (
        <Async state={people} skeleton="field" empty={(d) => d.length === 0}
          emptyState={<p role="note" className="alert alert-warning">You have no connections who can be named here. People you name must be connected with you, be adults{groupId ? " and be outside the group" : ""}.</p>}>
          {() => (step === 1 ? <Recipients people={list} rows={rows} onChange={setRows} /> : (
            <>
              <p style={{ margin: 0 }}>Release agents decide whether a release is right. Nothing opens until enough of them agree. Choose people who do not depend on each other.</p>
              <AgentsPicker people={list} value={agents} onChange={setAgents} />
              <PersonSelect label="Arbiter (optional)" people={list} value={arbiter} onChange={setArbiter} exclude={[...ids, ...agents.ids]} optional="No arbiter"
                hint="Someone neutral who can report that you broke your agreement with the recipients. You can always answer." />
            </>
          ))}
        </Async>
      )}
      {step === 3 && (
        <>
          <NumberField label="Check in every (days)" value={beat} onChange={setBeat} min={7} max={365} hint="We remind you several times before the date. One tap is enough." />
          <NumberField label="Waiting period (days)" value={wait} onChange={setWait} min={7} max={90} hint="After a missed check-in, this long remains to say “We are still here”." />
          {!daysProblem(beat, wait) && <Timeline beat={beat} wait={wait} k={agents.k} />}
          <Review title={title} depositor={depositor} rows={recipients} agents={agents} people={list} arbiter={arbiter} material={material} />
        </>
      )}
      <Problem text={err} />
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{step < 3 ? "Next" : busy ? "Making the deposit…" : "Make the deposit"}</button>
        {step > 0 ? <button type="button" className="btn" disabled={busy} onClick={() => go(step - 1)}>Back</button>
          : <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

function Recipients({ people, rows, onChange }: { people: Person[]; rows: RecipientRow[]; onChange: (r: RecipientRow[]) => void }) {
  const set = (i: number, p: Partial<RecipientRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...p } : r)));
  const taken = rows.map((r) => r.user_id).filter(Boolean);
  return (
    <>
      <p style={{ margin: 0 }}>These people can open the deposit after a release. They see its title now, but not what is inside.</p>
      {rows.map((r, i) => (
        <fieldset key={i} className="card stack" aria-label={`Recipient ${i + 1}`}>
          <RecipientFields people={people} row={r} exclude={taken} onChange={(p) => set(i, p)} />
          {rows.length > 1 && <div><button type="button" className="btn btn-sm" onClick={() => onChange(rows.filter((_, j) => j !== i))}>Remove recipient {i + 1}</button></div>}
        </fieldset>
      ))}
      {rows.length < 50 && taken.length < people.length && <div><button type="button" className="btn btn-sm" onClick={() => onChange([...rows, { user_id: "", licence_ref: "", until: "" }])}>Add another recipient</button></div>}
    </>
  );
}

export function RecipientFields({ people, row, exclude, onChange }: { people: Person[]; row: RecipientRow; exclude: string[]; onChange: (p: Partial<RecipientRow>) => void }) {
  return (
    <>
      <PersonSelect label="Person" people={people} value={row.user_id} exclude={exclude} onChange={(user_id) => onChange({ user_id })} />
      <Field label="Agreement (optional)" hint="For example the licence or contract that gives them this right.">
        {(p) => <input {...p} maxLength={200} value={row.licence_ref} onChange={(e) => onChange({ licence_ref: e.target.value })} />}
      </Field>
      <Field label="Until (optional)" hint="After this day they receive nothing, unless a release process had already started.">
        {(p) => <input {...p} type="date" value={row.until} onChange={(e) => onChange({ until: e.target.value })} />}
      </Field>
    </>
  );
}

function Timeline({ beat, wait, k }: { beat: number; wait: number; k: number }) {
  const [now] = useState(() => Date.now());
  const at = (n: number) => day(new Date(now + n * DAY).toISOString());
  return (
    <div>
      <h3>If nobody ever checks in again</h3>
      <ol>
        <li>Before {at(beat)}: we send reminders.</li>
        <li>{at(beat)}: the check-in is late. The release process starts once we could warn you, at the earliest that day.</li>
        <li>For {plural(wait, "more day")}: anyone on your side can still stop it with one tap.</li>
        <li>After that, about {at(beat + wait)}: your release agents are asked. It opens only when {k} of them agree.</li>
      </ol>
    </div>
  );
}

function Review({ title, depositor, rows, agents, people, arbiter, material }: {
  title: string; depositor: string; rows: RecipientRow[]; agents: Agents; people: Person[]; arbiter: string; material: Material | null;
}) {
  const name = (id: string) => people.find((p) => p.user_id === id)?.display_name ?? "Member";
  return (
    <div>
      <h3>Check before you send</h3>
      <dl className="kv">
        <div><dt>Deposit</dt><dd>{title} ({material?.sealed.name}), made for {depositor}</dd></div>
        <div><dt>Receives it</dt><dd>{rows.map((r) => name(r.user_id)).join(", ")}</dd></div>
        <div><dt>Release agents</dt><dd>{agents.ids.map(name).join(", ")}: {agents.k} must agree</dd></div>
        {arbiter && <div><dt>Arbiter</dt><dd>{name(arbiter)}</dd></div>}
        <div><dt>Key</dt><dd>{agents.mode === "threshold" ? "Split between the release agents. Agora cannot open it alone." : "Held by Agora."}</dd></div>
      </dl>
    </div>
  );
}
