"use client";
import { useEffect, useState } from "react";
import { Select } from "@/components/kit";
import { ifwevanish, type AgentsBody, type KeyMode, type Person, type PersonKey, type ProtectionBody } from "@/lib/api/ifwevanish";
import { myRegisteredKey } from "@/lib/vault/keyChange";
import { safetyCode } from "@/lib/crypto/recovery";
import { Field, Problem, useAct } from "./parts";
import { splitKey } from "./sealing";

export interface Agents { ids: string[]; k: number; mode: KeyMode }
export const NO_AGENTS: Agents = { ids: [], k: 2, mode: "threshold" };
export const MAX_AGENTS = 10;

export function agentsProblem(a: Agents, recipients: string[]): string | null {
  if (a.ids.length < 2) return "Choose at least two release agents.";
  if (a.k > a.ids.length) return "More agents must agree than you have chosen.";
  if (a.ids.filter((x) => recipients.includes(x)).length >= a.k) return "The recipients among your release agents could release it to themselves. Choose more agents who are not recipients.";
  return null;
}

/** The key, protected for these agents, ready to send. Reads the agents' vault keys fresh, just before splitting. */
export async function protect(a: Agents, keyB64: string, known: Record<string, string> = {}): Promise<ProtectionBody & AgentsBody> {
  const who = { release_agents: a.ids, k: a.k };
  if (a.mode === "server") return { ...who, key_b64: keyB64 };
  const keys = Object.fromEntries((await ifwevanish.keys(a.ids)).map((x) => [x.user_id, x.public_key ?? known[x.user_id]]));
  if (a.ids.some((id) => !keys[id])) throw new Error("Not every release agent has set up a vault key. Ask them to, choose someone else, or let Agora hold the key.");
  const mine = await myRegisteredKey().then((r) => r.key?.public_key, () => null);  // optional: only to change agents later
  return { ...who, ...(await splitKey(keyB64, a.ids.map((id) => ({ user_id: id, public_key: keys[id]! })), a.k, mine)) };
}

/** Who must agree to a release, how many of them, and who holds the key. `current`: agents of an existing deposit,
 * who may not be the viewer's own connections. */
export function AgentsPicker({ people, value, onChange, current = [], fixedMode }: {
  people: Person[]; value: Agents; onChange: (a: Agents) => void; current?: (Person & { public_key?: string | null })[]; fixedMode?: boolean;
}) {
  const [find, setFind] = useState("");
  const everyone = [...current, ...people.filter((p) => !current.some((c) => c.user_id === p.user_id))];
  const shown = everyone.filter((p) => value.ids.includes(p.user_id) || p.display_name.toLowerCase().includes(find.trim().toLowerCase()));
  function toggle(id: string, on: boolean) {
    const ids = on ? [...value.ids, id] : value.ids.filter((x) => x !== id);
    onChange({ ...value, ids, k: Math.max(2, Math.min(value.k, Math.max(2, ids.length))) });
  }
  return (
    <div className="stack">
      {everyone.length > 8 && <Field label="Find a person">{(p) => <input {...p} type="search" value={find} onChange={(e) => setFind(e.target.value)} />}</Field>}
      <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend style={{ padding: 0 }}>Release agents</legend>
        <div className="choice-grid">
          {shown.map((p) => (
            <label key={p.user_id} className="check">
              <input type="checkbox" checked={value.ids.includes(p.user_id)} disabled={!value.ids.includes(p.user_id) && value.ids.length >= MAX_AGENTS}
                onChange={(e) => toggle(p.user_id, e.target.checked)} /> {p.display_name}
            </label>
          ))}
        </div>
        {everyone.length < 2 && <span className="hint">You need at least two connections outside your group who can take this part.</span>}
      </fieldset>
      {value.ids.length >= 2 && (
        <Field label="How many of them must agree" hint={value.k === value.ids.length ? "All of them: if one is unreachable, nothing can be released. One spare agent is safer." : "The others are spares, in case someone cannot be reached."}>
          {(p) => <Select {...p} value={String(value.k)} onChange={(v) => onChange({ ...value, k: Number(v) })}
            options={value.ids.slice(1).map((_, i) => ({ value: String(i + 2), label: `${i + 2} of ${value.ids.length}` }))} />}
        </Field>
      )}
      {!fixedMode && (
        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend style={{ padding: 0 }}>Who holds the key</legend>
          <label className="check">
            <input type="radio" name="iwv-mode" checked={value.mode === "threshold"} onChange={() => onChange({ ...value, mode: "threshold" })} />
            <span><strong>Split between the release agents (recommended)</strong><br /><span className="small muted">Your browser splits the key and locks each piece to one agent. Agora cannot open the deposit on its own. The agents and the recipients each need a vault key.</span></span>
          </label>
          <label className="check">
            <input type="radio" name="iwv-mode" checked={value.mode === "server"} onChange={() => onChange({ ...value, mode: "server" })} />
            <span><strong>Agora holds the key</strong><br /><span className="small muted">Simpler: nobody needs a vault key. Agora gives out the key only when enough agents agree, but it could technically open the deposit.</span></span>
          </label>
        </fieldset>
      )}
      {value.mode === "threshold" && value.ids.length > 0 && <AgentKeys ids={value.ids} people={everyone} known={Object.fromEntries(current.map((c) => [c.user_id, c.public_key ?? ""]))} />}
    </div>
  );
}

function AgentKeys({ ids, people, known }: { ids: string[]; people: Person[]; known: Record<string, string> }) {
  const [keys, setKeys] = useState<Record<string, { key: string | null; code: string }>>({});
  const { err, act } = useAct();
  const wanted = ids.join(",");
  useEffect(() => {
    let live = true;
    const need = wanted.split(",");
    void act(async () => {
      const got: PersonKey[] = await ifwevanish.keys(need);
      const rows = await Promise.all(got.map(async (g) => {
        const key = g.public_key ?? (known[g.user_id] || null);
        return [g.user_id, { key, code: key ? await safetyCode(key) : "" }] as const;
      }));
      if (live) setKeys((old) => ({ ...old, ...Object.fromEntries(rows) }));
    });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload when the chosen people change, not on each render
  }, [wanted]);
  const name = (id: string) => people.find((p) => p.user_id === id)?.display_name ?? "This person";
  const missing = ids.filter((id) => keys[id] && !keys[id].key);
  const ready = ids.filter((id) => keys[id]?.key);
  return (
    <div className="stack">
      <Problem text={err} />
      {missing.map((id) => (
        <p key={id} role="note" className="alert alert-warning">{name(id)} has no vault key yet. Ask them to open Idea Vault and create one, then come back.</p>
      ))}
      {ready.length > 0 && (
        <details>
          <summary>Check that these are really their keys (optional)</summary>
          <p className="small muted">Call each agent and ask for the code shown on their own page in If We Vanish. It must match the code here.</p>
          <dl className="kv">{ready.map((id) => <div key={id}><dt>{name(id)}</dt><dd><code>{keys[id]!.code}</code></dd></div>)}</dl>
        </details>
      )}
    </div>
  );
}
