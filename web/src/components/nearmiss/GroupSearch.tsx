"use client";
/** Find a public group by name (private groups join a circle with its code instead). */
import { useState, type FormEvent } from "react";
import { groups, type GroupCard } from "@/lib/api/groups";
import { toast } from "@/components/kit";

export function GroupSearch({ label, action, exclude, onPick }: {
  label: string; action: string; exclude: string[]; onPick: (g: GroupCard) => void | Promise<void>;
}) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<GroupCard[] | null>(null);
  async function search(e?: FormEvent) {
    e?.preventDefault();
    try {
      setFound((await groups.explore(q.trim(), 8)).groups.filter((g) => !exclude.includes(g.id)));
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
  }
  return (
    <div className="stack">
      <div className="inline-ask">
        <input aria-label={label} placeholder={label} value={q} maxLength={100} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") void search(e); }} />
        <button type="button" className="btn btn-sm" onClick={() => void search()}>Search</button>
      </div>
      {found && found.length === 0 && <p className="small muted" role="status">No public group found. A private group can use a circle’s code.</p>}
      {found && found.length > 0 && (
        <ul className="nmr-list" aria-label="Groups found">
          {found.map((g) => (
            <li key={g.id} className="row">
              <span>{g.name}</span>
              <button type="button" className="btn btn-sm" aria-label={`${action} ${g.name}`}
                onClick={async () => { await onPick(g); setFound(null); setQ(""); }}>{action}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
