"use client";
import { useId, useState } from "react";
import { canSearch, search, type SearchResult } from "@/lib/api/search";
import { errText } from "@/lib/outsideear/words";

export interface AvoidPerson { id: string; name: string }
const MAX = 20;

function Removable({ label, onRemove }: { label: string; onRemove: () => void }) {
  return <li className="tag oe-chip">{label}<button type="button" aria-label={`Remove ${label}`} onClick={onRemove}>×</button></li>;
}

/** People and places an adviser must have no ties to: members found by name, plus free text for everyone else. */
export function PeopleToAvoid({ people, others, draft: q, onPeople, onOthers, onDraft: setQ }: {
  people: AvoidPerson[]; others: string[]; /** Typed but not added yet: the form counts it too when it is sent. */ draft: string;
  onPeople: (p: AvoidPerson[]) => void; onOthers: (o: string[]) => void; onDraft: (q: string) => void;
}) {
  const id = useId();
  const [found, setFound] = useState<SearchResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const typed = q.trim();
  async function look() {
    if (!typed) return;
    setBusy(true);
    setErr(null);
    try {
      const r = canSearch(typed) ? await search.queryQuietly(typed, "people", 6) : null;
      setFound(r?.results.filter((x) => x.type === "people" && !people.some((p) => p.id === x.id)) ?? []);
      if (r?.unavailable.people) setErr("Member search is busy. You can still add the name as written.");
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  }
  function clear() { setQ(""); setFound(null); setErr(null); }
  function addText() {
    if (typed && others.length < MAX && !others.includes(typed)) onOthers([...others, typed.slice(0, 200)]);
    clear();
  }
  return (
    <fieldset className="field">
      <legend>Who must not see this</legend>
      <p className="small muted">Your supervisor, anyone involved, people close to them, and your institution&rsquo;s web address (like uni.edu). Advisers tied to them are left out. Nobody is told, and no adviser ever sees this list.</p>
      <div className="row">
        <label htmlFor={id} className="sr-only">Name, email or institution web address</label>
        <input id={id} value={q} maxLength={200} autoComplete="off" placeholder="Name, email or uni.edu" style={{ flex: "1 1 200px" }}
          onChange={(e) => { setQ(e.target.value); setFound(null); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void look(); } }} />
        <button type="button" className="btn" disabled={!typed || busy} onClick={() => void look()}>{busy ? "Looking…" : "Find"}</button>
      </div>
      {err && <p role="alert" className="small alert-error-text">{err}</p>}
      {found && (
        <ul className="oe-items" aria-label="Members with this name">
          {found.map((r) => (
            <li key={r.id} className="spread">
              <span><strong>{r.title}</strong>{r.snippet && <span className="small muted"> {r.snippet}</span>}</span>
              <button type="button" className="btn btn-sm" aria-label={`Keep ${r.title} out`} disabled={people.length >= MAX}
                onClick={() => { onPeople([...people, { id: r.id, name: r.title }]); clear(); }}>Keep out</button>
            </li>
          ))}
          <li className="spread">
            <span className="small">{found.length ? "None of these?" : "No member found."} Keep out anyone called or linked to &ldquo;{typed}&rdquo;.</span>
            <button type="button" className="btn btn-sm" onClick={addText}>Add as written</button>
          </li>
        </ul>
      )}
      {people.length + others.length > 0 && (
        <ul className="row" aria-label="Kept out" style={{ listStyle: "none", padding: 0 }}>
          {people.map((p) => <Removable key={p.id} label={p.name} onRemove={() => onPeople(people.filter((x) => x.id !== p.id))} />)}
          {others.map((o) => <Removable key={o} label={o} onRemove={() => onOthers(others.filter((x) => x !== o))} />)}
        </ul>
      )}
      <p className="small muted">People you have blocked are left out already, with everyone tied to them.</p>
    </fieldset>
  );
}
