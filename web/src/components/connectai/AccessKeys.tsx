"use client";
// Access keys, for tools that cannot sign in. Each key belongs to its own AI identity; the key is shown once.
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { AccessKey, OwnAgent, ScopeInfo } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit";
import { AiLabel, Async, timeAgo } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { Activity } from "./Activity";
import { CopyField } from "./CopyField";
import { Disclosure } from "./Disclosure";
import { GroupAccess } from "./GroupAccess";
import { PermissionBoxes } from "./PermissionBoxes";
import { PostingRule } from "./PostingRule";

export interface FreshKey { name: string; token: string }
const said = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");

export function NewKeyForm({ scopes, onCreated }: { scopes: ScopeInfo[]; onCreated: (k: FreshKey) => void }) {
  const [name, setName] = useState("");
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [days, setDays] = useState("90");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = name.trim() !== "" && chosen.size > 0;
  return (
    <form className="stack" onSubmit={async (e) => {
      e.preventDefault();
      if (!ready) return;
      setBusy(true);
      setError(null);
      try {
        const agent = await byoagent.createAgent(name.trim());
        let token: string;
        try {
          token = (await byoagent.createKey(agent.id, { scopes: [...chosen], expires_in_days: Number(days), label: name.trim() })).token;
        } catch (err) {
          await byoagent.removeAgent(agent.id).catch(() => undefined);  // no half-made entry left behind
          throw err;
        }
        setName("");
        setChosen(new Set());
        onCreated({ name: agent.name, token });
      } catch (err) {
        setError(said(err));
      } finally {
        setBusy(false);
      }
    }}>
      <div className="field">
        <label htmlFor="key-name">Name for this AI</label>
        <input id="key-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
      </div>
      <PermissionBoxes legend="What it may do" scopes={scopes} chosen={chosen} onChange={setChosen} />
      <div className="field">
        <label htmlFor="key-days">The key stops working after</label>
        <Select id="key-days" value={days} onChange={setDays}
          options={[{ value: "30", label: "30 days" }, { value: "90", label: "90 days" }, { value: "365", label: "1 year" }]} />
      </div>
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
      <div><button type="submit" className="btn btn-primary" disabled={busy || !ready}>{busy ? "Creating…" : "Create key"}</button></div>
    </form>
  );
}

export function ShownOnce({ fresh, onDone }: { fresh: FreshKey; onDone: () => void }) {
  return (
    <section className="card stack" aria-labelledby="once-h">
      <h2 id="once-h">Your new key for {fresh.name}</h2>
      <p className="alert alert-error small" role="alert">
        Copy it now. Agora does not keep a copy and cannot show it again. Anyone who has it can act as this AI.
      </p>
      <CopyField label="Access key" value={fresh.token} secret />
      <p className="small muted">In your tool, send it as the header <code>Authorization: Bearer</code> followed by the key.</p>
      <div><button type="button" className="btn" onClick={onDone}>I have saved it</button></div>
    </section>
  );
}

const live = (k: AccessKey) => !k.revoked_at && (!k.expires_at || Date.parse(k.expires_at) > Date.now());

export function KeyHolder({ agent, scopes, onChange }: { agent: OwnAgent; scopes: ScopeInfo[]; onChange: () => void }) {
  const keys = useApi(() => byoagent.keys(agent.id), [agent.id]);
  const [error, setError] = useState<string | null>(null);
  async function run(what: () => Promise<unknown>, after: () => void) {
    setError(null);
    try { await what(); after(); } catch (e) { setError(said(e)); }
  }
  return (
    <li className="stack connectai-app">
      <h3>{agent.name} <AiLabel /></h3>
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
      <Async state={keys} empty={(d) => !d.some(live)} emptyState={<p className="small muted">No working key.</p>}>
        {(d) => (
          <ul className="connectai-list">
            {d.filter(live).map((k) => (
              <li key={k.id} className="stack">
                <p className="small flush">
                  Key starting <code>{k.prefix}</code>. {k.expires_at ? `Stops working on ${formatDate(k.expires_at)}. ` : ""}
                  {k.last_used_at ? `Last used ${timeAgo(k.last_used_at)}.` : "Not used yet."}
                </p>
                <p className="small muted flush">May: {k.scopes.map((s) => scopes.find((x) => x.scope === s)?.text ?? "another permission").join("; ")}.</p>
                <div>
                  <ConfirmButton label="Remove key" question="Remove this key? It stops working at once." yesLabel="Yes, remove"
                    onConfirm={() => run(() => byoagent.revokeKey(k.id), keys.reload)} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Async>
      <Disclosure label="Groups it can use" about={agent.name}>
        <GroupAccess agentId={agent.id} agentName={agent.name} fix="To change that, make a new key with the permission." />
      </Disclosure>
      {keys.data?.some((k) => live(k) && k.scopes.includes("groups.post")) && (
        <Disclosure label="Posting after reading" about={agent.name}>
          <PostingRule agentId={agent.id} agentName={agent.name} value={agent.after_reading ?? "ask"} onSaved={onChange} />
        </Disclosure>
      )}
      <Disclosure label="What it did" about={agent.name}><Activity agentId={agent.id} /></Disclosure>
      <div>
        <ConfirmButton label="Remove this AI" question={`Remove ${agent.name} and all its keys?`} yesLabel="Yes, remove"
          onConfirm={() => run(() => byoagent.removeAgent(agent.id), onChange)} />
      </div>
    </li>
  );
}
