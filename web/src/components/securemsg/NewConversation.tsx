"use client";
import { useEffect, useState, type FormEvent } from "react";
import type { SecurePerson } from "@/lib/api/securemsg";
import type { SecureDevice } from "@/lib/securemsg/client";
import { Skeleton } from "@/components/kit";
import { PaneHead, Problem, useAction } from "./bits";

/** Pick people by name from connections and groups. `onPeople` also hands over their names. */
export function PersonPicker({ device, chosen, onChange, exclude = [], max }: {
  device: SecureDevice; chosen: string[]; onChange: (ids: string[], people: SecurePerson[]) => void; exclude?: string[]; max: number;
}) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ people: SecurePerson[]; more: boolean } | null>(null);
  const [known, setKnown] = useState<Record<string, SecurePerson>>({});
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      device.people(q.trim()).then((r) => {
        if (!alive) return;
        setFound(r);
        setError(null);
        setKnown((k) => ({ ...k, ...Object.fromEntries(r.people.map((p) => [p.user_id, p])) }));
      }).catch((e: unknown) => { if (alive) setError(e); });
    }, q ? 250 : 0);
    return () => { alive = false; clearTimeout(t); };
  }, [device, q]);
  const people = (found?.people ?? []).filter((p) => !exclude.includes(p.user_id));
  const rows = [...chosen.map((id) => known[id]).filter((p) => p !== undefined), ...people.filter((p) => !chosen.includes(p.user_id))];
  const pick = (id: string, on: boolean) => {
    const next = on ? [...chosen, id] : chosen.filter((x) => x !== id);
    onChange(next, next.map((x) => known[x]).filter((p) => p !== undefined));
  };
  return (
    <div className="stack">
      <div className="field"><label htmlFor="sm-find">Find someone</label><input id="sm-find" type="search" value={q} autoComplete="off" onChange={(e) => setQ(e.target.value)} /></div>
      <Problem error={error} />
      {!found && !error ? <Skeleton variant="line" count={3} label="Loading people" /> : rows.length === 0 ? <p className="small muted">{q ? "Nobody by that name among your connections and groups." : "Nobody yet."}</p> : (
        <fieldset className="stack">
          <legend>People</legend>
          {rows.map((p) => {
            const on = chosen.includes(p.user_id);
            return (
              <label key={p.user_id} className="check"><input type="checkbox" checked={on} disabled={!on && chosen.length >= max} onChange={(e) => pick(p.user_id, e.target.checked)} />
                <span>{p.display_name}{!p.has_device && <span className="small muted"> · has not set up secure messages yet</span>}</span></label>
            );
          })}
        </fieldset>
      )}
      {found?.more && <p className="small muted">Type a name to see more people.</p>}
    </div>
  );
}

export function NewConversation({ device, maxGroup, onBack, onOpen }: { device: SecureDevice; maxGroup: number; onBack: () => void; onOpen: (thread: string) => void }) {
  const [ids, setIds] = useState<string[]>([]);
  const [people, setPeople] = useState<SecurePerson[]>([]);
  const [title, setTitle] = useState("");
  const { busy, error, run } = useAction();
  const group = ids.length > 1;
  function start(e: FormEvent) {
    e.preventDefault();
    void run(async () => onOpen((group ? await device.startGroup(ids, title) : await device.openDirect(people[0]!)).thread));
  }
  return (
    <form onSubmit={start} aria-label="New conversation" className="stack">
      <PaneHead title="New conversation" onBack={onBack} />
      <p className="small muted">Your connections and people in your groups. Choose one person, or up to {maxGroup - 1} for a small group.</p>
      <PersonPicker device={device} chosen={ids} max={maxGroup - 1} onChange={(i, p) => { setIds(i); setPeople(p); }} />
      {group && (
        <div className="field"><label htmlFor="sm-title">Name of the group (optional)</label><input id="sm-title" value={title} maxLength={80} autoComplete="off" onChange={(e) => setTitle(e.target.value)} />
          <span className="hint">Encrypted with your first message: Agora never sees it. Everyone you chose must accept before they get messages.</span></div>
      )}
      <Problem error={error} />
      <div><button className="btn btn-primary" disabled={busy || !ids.length}>{busy ? "Working…" : group ? "Start group" : "Open conversation"}</button></div>
    </form>
  );
}
