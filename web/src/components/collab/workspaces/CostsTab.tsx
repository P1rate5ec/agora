"use client";
import { useId, useRef, useState } from "react";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit";
import { When } from "@/lib/format/When";
import { AddMoney } from "./AddMoney";
import { workspaces, type Costs } from "./api";
import { Facts, Panel, Problem, nameOf, people, useAction, type TabProps } from "./Parts";
import { SplitFields, draftOf, splitOf } from "./SplitFields";
import { money, toMinor } from "./words";

export function CostsTab(p: TabProps & { sponsors: boolean }) {
  const { ws, role, me, members } = p;
  const s = useApi(() => workspaces.costs(ws.id), [ws.id, ws.state]);
  const [editing, setEditing] = useState(false);
  const live = ws.state !== "ending";
  return (
    <div className="stack">
      <Async state={s} skeleton="card">{(c) => (
        <>
          <Panel title="What it costs">
            <Facts items={[["Price", `${money(c.monthly_price_minor, c.currency)} a month`], ["In the group wallet", money(c.balance_minor, c.currency)],
              ["Next payment", c.next_charge_at ? <When at={c.next_charge_at} day /> : "Not started"]]} />
            <p className="small muted">The server is paid from the group wallet every 30 days. If it is empty, everyone gets a reminder; the server keeps running for {ws.grace_days} days, then it is saved and switched off.</p>
          </Panel>
          {live && <AddMoney wsId={ws.id} currency={c.currency} missing={Math.max(0, c.monthly_price_minor - c.balance_minor)} />}
          <Panel title="Who should pay what" intro="A suggestion for the group. Agora never takes this from anyone.">
            <ul className="ws-list" aria-label="Parts per month">{Object.entries(c.shares).map(([uid, n]) => <li key={uid}><span>{nameOf(members, uid)}{uid === me && " (you)"}</span><strong>{money(n, c.currency)}</strong></li>)}</ul>
            {role === "admin" && live && (editing
              ? <EditSplit {...p} costs={c} onDone={(changed) => { setEditing(false); if (changed) s.reload(); }} />
              : <div><button className="btn" onClick={() => setEditing(true)}>Change who pays what</button></div>)}
          </Panel>
          {role === "admin" && live && c.split.mode === "usage" && <UsageForm {...p} onDone={s.reload} />}
          {p.sponsors && live && <Sponsors {...p} currency={c.currency} />}
          {p.sponsors && live && <Pool currency={c.currency} />}
          {p.sponsors && live && <AddMoney currency={c.currency} />}
        </>
      )}</Async>
    </div>
  );
}

function EditSplit({ ws, me, members, costs, onDone }: TabProps & { costs: Costs; onDone: (changed: boolean) => void }) {
  const [d, setD] = useState(draftOf(costs.split, me));
  const { busy, error, run, setError } = useAction();
  return (
    <form className="stack" aria-label="Change who pays what" onSubmit={async (ev) => {
      ev.preventDefault();
      const split = splitOf(d);
      if (typeof split === "string") return setError(`${split}.`);
      if (await run("split", () => workspaces.setSplit(ws.id, split), "Saved")) onDone(true);
    }}>
      <SplitFields value={d} onChange={setD} members={people(members)} usage />
      <Problem text={error} />
      <div className="row"><button className="btn btn-primary" disabled={!!busy}>Save</button><button type="button" className="btn btn-ghost" onClick={() => onDone(false)}>Cancel</button></div>
    </form>
  );
}

function UsageForm({ ws, members, onDone }: TabProps & { onDone: () => void }) {
  const id = useId();
  const s = useApi(() => workspaces.usage(ws.id), [ws.id]);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const { busy, error, run, setError } = useAction();
  const humans = people(members);
  return (
    <Panel title="Use this month" intro="Any whole number that is fair: hours, jobs or gigabytes, the same measure for everyone. Until something is recorded, everyone pays the same.">
      <Async state={s} skeleton="line">{(u) => {
        const val = (uid: string) => draft[uid] ?? String(u.usage[uid] ?? "");
        return (
          <form className="stack" aria-label="Record use" onSubmit={async (ev) => {
            ev.preventDefault();
            const rows = humans.map((m) => [m.user_id, val(m.user_id).trim() || "0"] as const);
            if (rows.some(([, v]) => !/^\d{1,9}$/.test(v))) return setError("Use whole numbers.");
            if (rows.every(([, v]) => Number(v) === 0)) return setError("Fill in at least one number.");
            if (await run("usage", () => workspaces.setUsage(ws.id, Object.fromEntries(rows.map(([k, v]) => [k, Number(v)]))), "Use recorded")) { setDraft({}); s.reload(); onDone(); }
          }}>
            {humans.map((m) => <div key={m.user_id} className="spread"><label htmlFor={`${id}-${m.user_id}`}>{m.display_name}</label>
              <input id={`${id}-${m.user_id}`} className="ws-amount" type="number" min={0} step={1} value={val(m.user_id)} onChange={(ev) => setDraft({ ...draft, [m.user_id]: ev.target.value })} /></div>)}
            <Problem text={error} />
            <div><button className="btn" disabled={!!busy}>Record</button></div>
          </form>
        );
      }}</Async>
    </Panel>
  );
}

function Sponsors({ ws, me, role, members, currency }: TabProps & { currency: string }) {
  const id = useId();
  const s = useApi(() => workspaces.sponsors(ws.id), [ws.id]);
  const others = people(members).filter((m) => m.user_id !== me);
  const [who, setWho] = useState(others[0]?.user_id ?? "");
  const [amount, setAmount] = useState("");
  const { busy, error, run, setError } = useAction();
  async function add(ev: React.FormEvent) {
    ev.preventDefault();
    const minor = toMinor(amount);
    if (!minor) return setError("Give an amount, for example 5 or 7.50.");
    if (await run("add", () => workspaces.sponsor(ws.id, who, minor), "Saved. Thank you")) { setAmount(""); s.reload(); }
  }
  return (
    <Panel title="Help someone with their part" intro="You cover another member's part, up to an amount you choose. It is only taken from your wallet when a group admin collects it, once a month at most.">
      <Async state={s} skeleton="line">{(d) => (
        <>
          {d.sponsorships.length > 0 && <ul className="ws-list" aria-label="Who helps whom">{d.sponsorships.map((x) => (
            <li key={x.id}><span>{x.sponsor_user_id === me ? "You help" : `${nameOf(members, x.sponsor_user_id)} helps`} {x.beneficiary_user_id === me ? "you" : nameOf(members, x.beneficiary_user_id)}<br /><span className="small muted">Up to {money(x.max_monthly_minor, currency)} a month</span></span>
              {x.can_stop && <ConfirmButton label="Stop" yesLabel="Stop helping" danger={false} question="Stop from now on?" onConfirm={async () => { if (await run("stop", () => workspaces.stopSponsor(ws.id, x.id), "Stopped")) s.reload(); }} />}</li>
          ))}</ul>}
          {others.length > 0 && (
            <form className="row" aria-label="Help someone" onSubmit={add}>
              <div className="field"><label htmlFor={`${id}-w`}>Who</label><Select id={`${id}-w`} value={who} onChange={setWho} options={others.map((m) => ({ value: m.user_id, label: m.display_name }))} /></div>
              <div className="field"><label htmlFor={`${id}-a`}>Up to, a month ({currency})</label><input id={`${id}-a`} className="ws-amount" inputMode="decimal" value={amount} onChange={(ev) => setAmount(ev.target.value)} /></div>
              <button className="btn" disabled={!!busy}>Help with their part</button>
            </form>
          )}
          {role === "admin" && d.sponsorships.length > 0 && <div><ConfirmButton label="Collect this month's help" yesLabel="Collect" danger={false} question="Move the promised amounts into the group wallet now?" onConfirm={async () => {
            await run("settle", async () => {
              const r = await workspaces.settle(ws.id);
              if (r.settled.length === 0) throw new Error("There is nothing to collect: this month's help is already in the wallet.");
              const missed = r.settled.filter((x) => !x.ok).length;
              if (missed) throw new Error(`${missed} of ${r.settled.length} could not be collected: the helper's wallet does not hold enough.`);
            }, "Collected into the group wallet");
          }} /></div>}
          <Problem text={error} />
        </>
      )}</Async>
    </Panel>
  );
}

function Pool({ currency }: { currency: string }) {
  const id = useId();
  const [amount, setAmount] = useState("");
  const request = useRef<string | null>(null);  // the same id on a second try, so a lost answer never gives twice
  const { busy, error, run, setError } = useAction();
  return (
    <Panel title="Give to the shared fund" intro="Agora's staff use this fund to help groups that cannot pay for their server. It comes out of your own wallet and cannot be taken back.">
      <form className="row" aria-label="Give to the shared fund" onSubmit={async (ev) => {
        ev.preventDefault();
        const minor = toMinor(amount);
        if (!minor) return setError("Give an amount, for example 5 or 7.50.");
        request.current ??= crypto.randomUUID();
        const ok = await run("give", async () => { if (!(await workspaces.donate(minor, request.current!)).ok) throw new Error("Your wallet does not hold enough."); }, "Given. Thank you");
        if (ok) { request.current = null; setAmount(""); }
      }}>
        <div className="field"><label htmlFor={`${id}-a`}>Amount ({currency})</label><input id={`${id}-a`} className="ws-amount" inputMode="decimal" value={amount} onChange={(ev) => { setAmount(ev.target.value); request.current = null; }} /></div>
        <button className="btn" disabled={!!busy}>Give</button>
      </form>
      <Problem text={error} />
    </Panel>
  );
}
