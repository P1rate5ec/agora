"use client";
import { useState } from "react";
import { Select } from "@/components/kit";
import { sha256Hex } from "@/lib/browserCrypto";
import { humanhand, type Evidence, type HumanRecord, type Pickables } from "@/lib/api/humanhand";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";

const today = () => new Date().toISOString().slice(0, 10);

/** Evidence chosen by name: a file on this device (only its fingerprint is sent), one of my seals or registered items. */
export function EvidencePicker({ picks, value, onChange }: { picks: Pickables; value: Evidence[]; onChange: (v: Evidence[]) => void }) {
  const [busy, setBusy] = useState(false);
  const options = [
    ...picks.seals.map((s) => ({ value: `seal:${s.id}`, label: `Seal: ${s.kind}, ${formatDay(s.sealed_at)}` })),
    ...picks.titles.map((t) => ({ value: `ipregistry:${t.id}`, label: `Registered item: ${t.title}` })),
  ];
  const addSaved = (key: string) => {
    const [type, ref] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
    const label = String(options.find((o) => o.value === key)?.label ?? type);
    // Other readers of the record see the label, so an item's title is not put in it.
    if (!value.some((e) => e.ref === ref)) onChange([...value, { type, ref, label: type === "ipregistry" ? "Registered item" : label, title: label }]);
  };
  return (
    <fieldset className="field">
      <legend>Evidence (optional)</legend>
      {value.length > 0 && (
        <ul className="stack" aria-label="Attached evidence">
          {value.map((e, i) => (
            <li key={`${e.ref ?? ""}${e.sha256 ?? ""}`} className="spread">
              <span>{e.title ?? e.label}</span>
              <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove evidence ${e.title ?? e.label}`} onClick={() => onChange(value.filter((_, n) => n !== i))}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <label className="stack">
        <span className="small">Add a file from this device</span>
        <input type="file" disabled={busy} onChange={async (ev) => {
          const input = ev.currentTarget;
          const file = input.files?.[0];
          if (!file) return;
          setBusy(true);
          try {
            const sha256 = await sha256Hex(file);
            if (!value.some((e) => e.sha256 === sha256)) onChange([...value, { type: "file", sha256, label: file.name.slice(0, 200) }]);
          } finally {
            setBusy(false);
            input.value = "";
          }
        }} />
      </label>
      <p className="hint">Only a fingerprint of the file and its name are recorded. Keep the file: you will need it to show what the fingerprint stands for.</p>
      {options.length > 0 && <Select aria-label="Add a seal or registered item" value="" onChange={addSaved} options={[{ value: "", label: "Add one of my seals or registered items", disabled: true }, ...options]} />}
    </fieldset>
  );
}

export function ContributionForm({ record, onAdded }: { record: HumanRecord; onAdded: () => void }) {
  const state = useApi(() => Promise.all([humanhand.categories(), humanhand.pickables()]), [record.id]);
  return (
    <Async state={state}>{([cats, picks]) => <Form record={record} categories={cats.categories} picks={picks} onAdded={onAdded} />}</Async>
  );
}

function Form({ record, categories, picks, onAdded }: { record: HumanRecord; categories: Record<string, string>; picks: Pickables; onAdded: () => void }) {
  const [who, setWho] = useState("");
  const [category, setCategory] = useState("");
  const [when, setWhen] = useState(today);
  const [summary, setSummary] = useState("");
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const people = record.group_id ? picks.groups.find((g) => g.id === record.group_id)?.members ?? [] : picks.connections;
  return (
    <form className="stack" aria-label="Add what a person did" onSubmit={async (e) => {
      e.preventDefault();
      if (!category) { setError("Choose what kind of work it was."); return; }
      setBusy(true);
      setError("");
      try {
        await humanhand.addContribution(record.id, { category, happened_at: when, summary, evidence: evidence.map(({ type, ref, sha256, label }) => ({ type, ref, sha256, label })), ...(who ? { user_id: who } : {}) });
        setSummary("");
        setEvidence([]);
        onAdded();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not add it.");
      } finally {
        setBusy(false);
      }
    }}>
      <div className="field">
        <label htmlFor="hh-who">Who did it</label>
        <Select id="hh-who" value={who} onChange={setWho} options={[{ value: "", label: "Me" }, ...people.map((p) => ({ value: p.id, label: p.name }))]} />
        <p className="hint">Anyone you name has to confirm their part before the record can be sealed.</p>
      </div>
      <div className="field">
        <label htmlFor="hh-what">What kind of work</label>
        <Select id="hh-what" value={category} onChange={setCategory} options={[{ value: "", label: "Choose one", disabled: true }, ...Object.entries(categories).map(([value, label]) => ({ value, label }))]} />
      </div>
      <div className="field">
        <label htmlFor="hh-when">When</label>
        <input id="hh-when" type="date" required max={today()} value={when} onChange={(e) => setWhen(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="hh-summary">What they did, in a sentence or two</label>
        <textarea id="hh-summary" maxLength={2000} value={summary} onChange={(e) => setSummary(e.target.value)} />
      </div>
      <EvidencePicker picks={picks} value={evidence} onChange={setEvidence} />
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Adding…" : "Add this contribution"}</button></div>
    </form>
  );
}

export function AiUseForm({ record, onAdded }: { record: HumanRecord; onAdded: () => void }) {
  const [tool, setTool] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    setNote("");
    try {
      await fn();
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save it.");
    }
  };
  return (
    <form className="stack" aria-label="Add how AI was used" onSubmit={(e) => {
      e.preventDefault();
      void run(async () => {
        await humanhand.addAiUse(record.id, { agent_or_model: tool, tasks: tasks.split(/[\n,]/).map((t) => t.trim()).filter(Boolean) });
        setTool("");
        setTasks("");
      });
    }}>
      <div className="field">
        <label htmlFor="hh-tool">AI tool or assistant</label>
        <input id="hh-tool" required maxLength={200} value={tool} onChange={(e) => setTool(e.target.value)} placeholder="The name of the model or assistant" />
      </div>
      <div className="field">
        <label htmlFor="hh-tasks">What it helped with</label>
        <input id="hh-tasks" value={tasks} onChange={(e) => setTasks(e.target.value)} placeholder="Literature search, code drafting" />
        <p className="hint">Separate tasks with commas.</p>
      </div>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      {note && <p role="status" className="small">{note}</p>}
      <div className="row">
        <button type="submit" className="btn">Add AI use</button>
        {record.can_import_ai && (
          <button type="button" className="btn btn-ghost" onClick={() => void run(async () => {
            const out = await humanhand.importAiUses(record.id);
            setNote(out.imported.length ? `Added ${out.imported.length} from your group's AI log.` : "Your group's AI log has nothing to add.");
          })}>Bring in our group assistant&apos;s log</button>
        )}
      </div>
    </form>
  );
}
