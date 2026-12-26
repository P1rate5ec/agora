"use client";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { toast } from "@/components/kit";
import { Async } from "@/components/ui";
import { VaultKeyPanel } from "@/components/vault/VaultKeyPanel";
import { ifwevanish, type Deposit, type Person } from "@/lib/api/ifwevanish";
import { useApi } from "@/lib/useApi";
import type { Identity } from "@/lib/vault/crypto";
import { AgentsPicker, agentsProblem, protect, type Agents } from "./AgentsPicker";
import { MaterialPicker, materialBody, materialProblem, type Material } from "./MaterialPicker";
import { Field, NumberField, PersonSelect, Problem, useAct } from "./parts";
import { daysProblem, RecipientFields, recipientBody, type RecipientRow } from "./Setup";
import { openOwnKey } from "./sealing";
import { day } from "./words";

type Panel = "settings" | "recipients" | "agents" | "version" | "cancel";
const PANELS: { id: Panel; label: string }[] = [
  { id: "version", label: "New version" }, { id: "recipients", label: "Recipients" }, { id: "agents", label: "Release agents" },
  { id: "settings", label: "Title and timing" }, { id: "cancel", label: "Cancel deposit" },
];
interface Part { d: Deposit; people: Person[]; save: (fn: () => Promise<Deposit>, done: string) => Promise<boolean>; busy: boolean; fail: (m: string) => void }

export function Manage({ d, onChange }: { d: Deposit; onChange: (d: Deposit) => void }) {
  const [open, setOpen] = useState<Panel | null>(null);
  const people = useApi(() => ifwevanish.people(d.group_id ?? undefined), [d.group_id]);
  const { busy, err, act, setErr } = useAct();
  async function save(fn: () => Promise<Deposit>, done: string) {
    const n = await act(fn);
    if (n) { onChange(n); toast(done); setOpen(null); }
    return !!n;
  }
  const part = (list: Person[]): Part => ({ d, people: list, save, busy, fail: setErr });
  return (
    <section className="card stack" aria-label="Manage">
      <h2>Manage</h2>
      <div className="row">
        {PANELS.filter((p) => p.id !== "cancel" || !d.cancel_at).map((p) => (
          <button key={p.id} type="button" className="btn btn-sm" aria-expanded={open === p.id} onClick={() => { setErr(null); setOpen(open === p.id ? null : p.id); }}>{p.label}</button>
        ))}
      </div>
      {open === "cancel" && (
        <div className="stack">
          <p style={{ margin: 0 }}>A cancellation takes effect after 7 days. The key is then destroyed and nobody can receive the deposit. Until then any admin can stop it. The people you named are told.</p>
          <div><ConfirmButton className="" label="Cancel this deposit" question="Cancel it in 7 days?" yesLabel="Yes, cancel it" onConfirm={async () => { await save(() => ifwevanish.cancel(d.id), "It will be cancelled in 7 days."); }} /></div>
        </div>
      )}
      {open && open !== "cancel" && (
        <Async state={people} skeleton="field">
          {(list) => (open === "settings" ? <Settings {...part(list)} /> : open === "recipients" ? <RecipientsPart {...part(list)} />
            : open === "agents" ? <AgentsPart {...part(list)} /> : <VersionPart {...part(list)} />)}
        </Async>
      )}
      <Problem text={err} />
    </section>
  );
}

function Settings({ d, people, save, busy, fail }: Part) {
  const [title, setTitle] = useState(d.title);
  const [beat, setBeat] = useState(d.heartbeat_days);
  const [wait, setWait] = useState(d.challenge_days);
  const [arbiter, setArbiter] = useState(d.arbiter_id ?? "");
  const listed = d.arbiter_id && !people.some((p) => p.user_id === d.arbiter_id) ? [{ user_id: d.arbiter_id, display_name: d.names[d.arbiter_id] ?? "Member" }, ...people] : people;
  return (
    <form className="stack" aria-label="Title and timing" noValidate onSubmit={(e) => {
      e.preventDefault();
      const bad = title.trim() ? daysProblem(beat, wait) : "Give the deposit a title.";
      if (bad) return fail(bad);
      void save(() => ifwevanish.settings(d.id, { title: title.trim(), heartbeat_days: beat, challenge_days: wait, ...(arbiter !== (d.arbiter_id ?? "") ? { arbiter_id: arbiter } : {}) }), "Saved.");
    }}>
      <Field label="Title">{(p) => <input {...p} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
      <NumberField label="Check in every (days)" value={beat} onChange={setBeat} min={7} max={365} />
      <NumberField label="Waiting period (days)" value={wait} onChange={setWait} min={7} max={90} />
      <PersonSelect label="Arbiter" people={listed} value={arbiter} onChange={setArbiter} optional="No arbiter" exclude={[...d.agents.map((a) => a.user_id), ...d.beneficiaries.map((b) => b.user_id)]} />
      <div><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button></div>
    </form>
  );
}

function RecipientsPart({ d, people, save, busy, fail }: Part) {
  const [row, setRow] = useState<RecipientRow>({ user_id: "", licence_ref: "", until: "" });
  const active = d.beneficiaries.filter((b) => b.active);
  return (
    <div className="stack">
      {active.length > 0 && (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>{active.map((b) => (
          <li key={b.user_id} className="spread"><span>{d.names[b.user_id] ?? "Member"} <span className="small muted">{b.active_until ? `until ${day(b.active_until)}` : ""}</span></span>
            <ConfirmButton label={`Remove ${d.names[b.user_id] ?? "this recipient"}`} question="They will receive nothing. Continue?" yesLabel="Remove" onConfirm={async () => { await save(() => ifwevanish.removeRecipient(d.id, b.user_id), "Removed."); }} /></li>
        ))}</ul>
      )}
      <form className="stack" aria-label="Add a recipient" onSubmit={(e) => {
        e.preventDefault();
        if (!row.user_id) return fail("Choose a person first.");
        void save(() => ifwevanish.addRecipient(d.id, recipientBody(row)), "Added. They were told.");
      }}>
        <h3 style={{ margin: 0 }}>Add a recipient</h3>
        <RecipientFields people={people} row={row} exclude={active.map((b) => b.user_id)} onChange={(p) => setRow({ ...row, ...p })} />
        <div><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Adding…" : "Add recipient"}</button></div>
      </form>
    </div>
  );
}

const currentAgents = (d: Deposit) => d.agents.map((a) => ({ user_id: a.user_id, display_name: d.names[a.user_id] ?? "Member", public_key: a.public_key }));
const startAgents = (d: Deposit): Agents => ({ ids: d.agents.map((a) => a.user_id), k: Math.min(d.k, Math.max(2, d.agents.length)), mode: d.mode });
const knownKeys = (d: Deposit) => Object.fromEntries(d.agents.filter((a) => a.public_key).map((a) => [a.user_id, a.public_key!]));
const activeRecipients = (d: Deposit) => d.beneficiaries.filter((b) => b.active).map((b) => b.user_id);

function AgentsPart({ d, people, save, busy, fail }: Part) {
  const [agents, setAgents] = useState<Agents>(() => startAgents(d));
  const [identity, setIdentity] = useState<Identity | null>(null);
  if (!d.can_resplit) return <p role="note" className="alert">Only the person who uploaded this version, with their vault key, can split its key again. To change the release agents, upload the material again under “New version”.</p>;
  const split = d.mode === "threshold";
  if (split && !identity) return <div className="stack"><p style={{ margin: 0 }}>To give the key pieces to other people, your browser has to open your own copy of the key. Unlock your vault key.</p><VaultKeyPanel identity={identity} onIdentity={setIdentity} /></div>;
  return (
    <form className="stack" aria-label="Release agents" onSubmit={(e) => {
      e.preventDefault();
      const bad = agentsProblem(agents, activeRecipients(d));
      if (bad) return fail(bad);
      void save(async () => {
        if (!split) return ifwevanish.setAgents(d.id, { release_agents: agents.ids, k: agents.k });
        const own = await ifwevanish.ownerKey(d.id);
        return ifwevanish.setAgents(d.id, await protect(agents, await openOwnKey(own.envelope, identity!), knownKeys(d)));
      }, "The release agents were changed.");
    }}>
      <AgentsPicker people={people} current={currentAgents(d)} value={agents} onChange={setAgents} fixedMode />
      <p className="small muted" style={{ margin: 0 }}>{split ? "New key pieces are made for everyone. The old pieces are deleted from Agora." : "Agora keeps holding the key. To split it instead, upload a new version."}</p>
      <div><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save release agents"}</button></div>
    </form>
  );
}

function VersionPart({ d, people, save, busy, fail }: Part) {
  const [material, setMaterial] = useState<Material | null>(null);
  const [agents, setAgents] = useState<Agents>(() => ({ ...startAgents(d), mode: "threshold" }));
  const [note, setNote] = useState("");
  return (
    <form className="stack" aria-label="New version" noValidate onSubmit={(e) => {
      e.preventDefault();
      const bad = materialProblem(material) ?? agentsProblem(agents, activeRecipients(d));
      if (bad) return fail(bad);
      void save(async () => ifwevanish.newVersion(d.id, { ...(await materialBody(material!)), ...(await protect(agents, material!.sealed.keyB64, knownKeys(d))), ...(note.trim() ? { note: note.trim() } : {}) }), "The new version replaced the old one.");
    }}>
      <p style={{ margin: 0 }}>The new version replaces version {d.version}. The old key is destroyed. It also counts as a check-in.</p>
      <MaterialPicker value={material} onChange={setMaterial} />
      <Field label="What changed (optional)">{(p) => <input {...p} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      <AgentsPicker people={people} current={currentAgents(d)} value={agents} onChange={setAgents} />
      <div><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Uploading…" : "Upload new version"}</button></div>
    </form>
  );
}
