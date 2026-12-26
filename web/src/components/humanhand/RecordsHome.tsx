"use client";
import { useState } from "react";
import Link from "next/link";
import { Select, YourTurn } from "@/components/kit";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { humanhand, type HumanRecord, type Pickables } from "@/lib/api/humanhand";
import { useApi } from "@/lib/useApi";

/** Step 1 of a new record: name the work, optionally the group and registered item. The record page does the rest. */
export function NewRecord({ picks, onCreated }: { picks: Pickables; onCreated: (r: HumanRecord) => void }) {
  const [title, setTitle] = useState("");
  const [group, setGroup] = useState("");
  const [item, setItem] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="stack card" aria-labelledby="hh-new" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      setError("");
      try {
        onCreated(await humanhand.create({ title, ...(group ? { group_id: group } : {}), ...(item ? { item_id: item } : {}) }));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not start the record.");
        setBusy(false);
      }
    }}>
      <h2 id="hh-new">Start a record</h2>
      <ol className="small">
        <li>Name the work.</li>
        <li>Say who did what, how AI was used, and attach evidence.</li>
        <li>Everyone named confirms their part, then you seal it.</li>
      </ol>
      <div className="field">
        <label htmlFor="hh-title">Name of the work</label>
        <input id="hh-title" required maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      {picks.groups.length > 0 && (
        <div className="field">
          <label htmlFor="hh-group">Group</label>
          <Select id="hh-group" value={group} onChange={setGroup} options={[{ value: "", label: "No group, just me and my connections" }, ...picks.groups.map((g) => ({ value: g.id, label: g.name }))]} />
          <p className="hint">Everyone in the group can see the record and add to it.</p>
        </div>
      )}
      {picks.titles.length > 0 && (
        <div className="field">
          <label htmlFor="hh-item">Registered item (optional)</label>
          <Select id="hh-item" value={item} onChange={setItem} options={[{ value: "", label: "None" }, ...picks.titles.map((t) => ({ value: t.id, label: t.title }))]} />
        </div>
      )}
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Starting…" : "Next: add who did what"}</button></div>
    </form>
  );
}

const waitingForMe = (r: HumanRecord) => r.status === "draft" && r.human_contributions.some((c) => c.is_me && c.state === "waiting");

export function RecordList({ records }: { records: HumanRecord[] }) {
  if (!records.length) return <EmptyState text="No records yet. Start one below." />;
  const sorted = [...records].sort((a, b) => Number(waitingForMe(b)) - Number(waitingForMe(a)));
  return (
    <ul className="stack" aria-label="Your records" style={{ listStyle: "none", padding: 0 }}>
      {sorted.map((r) => (
        <li key={r.id} className="card spread">
          <Link href={`/human-hand/${r.id}`}>{r.title}{r.version > 1 ? ` (version ${r.version})` : ""}</Link>
          {waitingForMe(r) ? <YourTurn>Confirm your part</YourTurn> : <StatusTag status={r.status} label={r.status === "sealed" ? "Sealed" : "Draft"} />}
        </li>
      ))}
    </ul>
  );
}

export function RecordsHome({ onCreated }: { onCreated: (r: HumanRecord) => void }) {
  const state = useApi(() => Promise.all([humanhand.list(), humanhand.pickables()]), []);
  return (
    <Async state={state}>
      {([records, picks]) => (
        <div className="stack">
          <RecordList records={records} />
          <NewRecord picks={picks} onCreated={onCreated} />
        </div>
      )}
    </Async>
  );
}
