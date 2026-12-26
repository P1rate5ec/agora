"use client";
import { useId, useState, type FormEvent } from "react";
import { Select } from "@/components/kit/Select";
import { groups as groupsApi } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { RulesFields, draftOf, readDraft } from "./RulesForm";
import { coops, type Coop, type PlaceKind } from "./client";
import { Part, Problem, useAction } from "./parts";
import { DEFAULT_RULES, PLACES } from "./words";

export function FoundForm({ onCancel, onFounded }: { onCancel: () => void; onFounded: (c: Coop) => void }) {
  const id = useId();
  const groups = useApi(() => groupsApi.mine(), []);
  const admin = (groups.data ?? []).filter((g) => g.my_role === "admin" && g.kind === "study");
  const [group, setGroup] = useState("");
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [base, setBase] = useState("");
  const [place, setPlace] = useState<PlaceKind>("workspace");
  const [draft, setDraft] = useState(() => draftOf(DEFAULT_RULES));
  const { busy, error, setError, act } = useAction();
  const chosen = group || admin[0]?.id || "";
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Give the co-op a name.");
    const rules = readDraft(draft);
    if (typeof rules === "string") return setError(rules);
    await act(async () => onFounded(await coops.found({
      group_id: chosen, name: name.trim(), purpose: purpose.trim(), base_model: base.trim(), rulebook: rules, training_location: { kind: place },
    })));
  }
  if (groups.error) return <Part title="Start a co-op"><Problem text={groups.error} /></Part>;
  if (groups.data && !admin.length) {
    return (
      <Part title="Start a co-op">
        <p>A co-op is made of groups, and only an admin can bring a group in. You run no group yet.</p>
        <div><button type="button" className="btn" onClick={onCancel}>Back</button></div>
      </Part>
    );
  }
  return (
    <Part title="Start a co-op">
      <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Start a co-op" noValidate>
        <div className="field"><label htmlFor={`${id}-g`}>Your group</label>
          <Select id={`${id}-g`} value={chosen} onChange={setGroup} options={admin.map((g) => ({ value: g.id, label: g.name }))} />
          <span className="hint">You will speak and vote for this group. An admin can choose someone else later.</span></div>
        <div className="field"><label htmlFor={`${id}-n`}>Name</label><input id={`${id}-n`} type="text" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="field"><label htmlFor={`${id}-p`}>What the model is for</label><textarea id={`${id}-p`} rows={3} maxLength={2000} value={purpose} onChange={(e) => setPurpose(e.target.value)} /></div>
        <div className="field"><label htmlFor={`${id}-b`}>Model to start from (optional)</label><input id={`${id}-b`} type="text" maxLength={200} value={base} onChange={(e) => setBase(e.target.value)} /></div>
        <div className="field"><label htmlFor={`${id}-l`}>Where you plan to train</label>
          <Select id={`${id}-l`} value={place} onChange={(v) => setPlace(v as PlaceKind)} options={Object.entries(PLACES).map(([value, p]) => ({ value, label: p.label }))} />
          <span className="hint">{PLACES[place].help} You can choose another place for each round.</span></div>
        <h3>The rules</h3>
        <p className="small muted">Every group that joins agrees to these. Changing them later needs a yes from every group.</p>
        <RulesFields value={draft} onChange={setDraft} />
        <p className="notice" role="note">This is an agreement between groups, not a company, and not legal advice. Have it checked before you rely on it, together with the data rules of each group’s university.</p>
        <Problem text={error} />
        <div className="row">
          <button type="submit" className="btn btn-primary" disabled={busy || !chosen}>{busy ? "Starting…" : "Start the co-op"}</button>
          <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
        </div>
      </form>
    </Part>
  );
}
