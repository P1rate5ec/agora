"use client";
// Picks another group (one the member need not belong to) for forms that name the other party of a session,
// package or proposal. Public groups are found by name in the group directory; a private group is not listed
// anywhere, so its id (shown to its members on the group page) can be pasted instead.
import { useState } from "react";
import { groups, type GroupCard } from "@/lib/api/groups";

export function OtherGroupInput({ name, id, required }: { name: string; id: string; required?: boolean }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<GroupCard[] | null>(null);
  const [picked, setPicked] = useState<{ id: string; name: string } | null>(null);
  const [byId, setById] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function search() {
    setBusy(true);
    setErr(null);
    try {
      const out = await groups.explore(q.trim(), 8);
      setFound(out.groups.filter((g) => g.my_state !== "member"));
    } catch (e) {
      setFound(null);
      setErr(e instanceof Error ? `Could not search groups: ${e.message}` : "Could not search groups.");
    } finally {
      setBusy(false);
    }
  }

  if (picked) {
    return (
      <div className="row">
        <input type="hidden" name={name} value={picked.id} />
        <span id={id} className="tag">{picked.name}</span>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPicked(null)}>Choose another group</button>
      </div>
    );
  }
  if (byId) {
    return (
      <div className="row">
        <input id={id} name={name} required={required} placeholder="The group's id (its members see it on the group page)" style={{ flex: 1 }} autoComplete="off" />
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setById(false)}>Search by name instead</button>
      </div>
    );
  }
  return (
    <div className="stack">
      <div className="row">
        {/* Not a form field: only the picked group's id is sent. Enter searches instead of submitting the form. */}
        <input id={id} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search public groups by name" style={{ flex: 1 }} autoComplete="off"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void search(); } }} />
        <button type="button" className="btn btn-sm" onClick={() => void search()} disabled={busy}>{busy ? "Searching…" : "Search"}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setById(true)}>Enter a group id</button>
      </div>
      {/* Keeps the browser's "required" check working while nothing is picked. */}
      {required && <input name={name} required aria-hidden tabIndex={-1} value="" onChange={() => undefined}
        style={{ position: "absolute", opacity: 0, height: 0, width: 0, pointerEvents: "none" }} />}
      {err && <span role="alert" className="small alert-error">{err}</span>}
      {found && found.length === 0 && <span className="small muted" role="status">No public group matches. A private group is not listed: ask its members for the group id.</span>}
      {found && found.length > 0 && (
        <ul className="stack" aria-label="Groups found" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {found.map((g) => (
            <li key={g.id} className="spread">
              <span><strong>{g.name}</strong> <span className="small muted">{g.member_count} {g.member_count === 1 ? "member" : "members"}</span></span>
              <button type="button" className="btn btn-sm" onClick={() => setPicked({ id: g.id, name: g.name })}>Choose {g.name}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
