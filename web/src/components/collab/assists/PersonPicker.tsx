"use client";
import { useEffect, useId, useState } from "react";
import { requests } from "@/lib/api";
import { canSearch, search } from "@/lib/api/search";
import { useApi } from "@/lib/useApi";
import { Avatar } from "@/components/kit";

export interface Person { id: string; name: string }

/** Choose a member from your connections or by name. No ids to type. */
export function PersonPicker({ value, onPick }: { value: Person | null; onPick: (p: Person | null) => void }) {
  const id = useId();
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTerm(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);
  const searching = canSearch(term);
  const friends = useApi(() => requests.connections().catch(() => []), []);
  const found = useApi(() => (searching ? search.queryQuietly(term, "people", 8) : Promise.resolve(null)), [term]);

  if (value) {
    return (
      <div className="field">
        <span className="small muted">Who helped you</span>
        <div className="row">
          <Avatar userId={value.id} name={value.name} size="sm" />
          <strong>{value.name}</strong>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => onPick(null)}>Choose someone else</button>
        </div>
      </div>
    );
  }
  const list: Person[] = searching
    ? (found.data?.results ?? []).map((r) => ({ id: r.id, name: r.title }))
    : (friends.data ?? []).map((c) => ({ id: c.user_id, name: c.display_name }));
  const resting = found.data?.unavailable.people;
  return (
    <div className="field">
      <label htmlFor={id}>Who helped you</label>
      <input id={id} type="search" autoComplete="off" placeholder="Type a name" value={q} onChange={(ev) => setQ(ev.target.value)} />
      <p className="hint" role="status" style={{ margin: 0 }}>
        {found.error ?? resting ?? (searching
          ? found.loading ? "Searching…" : list.length ? `${list.length} found` : "No one by that name."
          : list.length ? "Your connections, or search by name (3 letters or more)." : "Search by name (3 letters or more).")}
      </p>
      {list.length > 0 && (
        <ul className="row" aria-label={searching ? "Search results" : "Your connections"} style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {list.slice(0, 8).map((p) => (
            <li key={p.id}>
              <button type="button" className="btn btn-sm" onClick={() => { onPick(p); setQ(""); }}>{p.name}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
