"use client";
import { useId } from "react";
import { Avatar } from "@/components/kit/Avatar";
import { Select } from "@/components/kit/Select";
import { groups } from "@/lib/api/groups";
import { requests } from "@/lib/api/requests";
import { useApi } from "@/lib/useApi";
import s from "./evidence.module.css";

export interface Person { user_id: string; name: string }

/** The people a member can name: their connections and, with `groupId`, that group's members. */
export function usePeople(groupId?: string | null) {
  return useApi(async (): Promise<Person[]> => {
    const [mine, members] = await Promise.all([requests.connections(), groupId ? groups.members(groupId) : Promise.resolve([])]);
    const all = new Map([...members, ...mine].map((p) => [p.user_id, p.display_name || "Unnamed member"]));
    return [...all].map(([user_id, name]) => ({ user_id, name })).sort((a, b) => a.name.localeCompare(b.name));
  }, [groupId ?? ""]);
}

/** Choose people by name. `exclude` hides people who cannot be picked (yourself, someone chosen elsewhere). */
export function PeoplePicker({ label, hint, value, onChange, groupId, exclude = [], only, max = 20 }: {
  label: string; hint?: string; value: Person[]; onChange: (p: Person[]) => void; groupId?: string | null; exclude?: string[]; max?: number;
  /** Offer only these people (e.g. members of the group, not your other connections). */ only?: (userId: string) => boolean;
}) {
  const id = useId();
  const people = usePeople(groupId);
  const taken = new Set([...exclude, ...value.map((p) => p.user_id)]);
  const free = (people.data ?? []).filter((p) => !taken.has(p.user_id) && (!only || only(p.user_id)));
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {value.length > 0 && (
        <ul className={s.people}>
          {value.map((p) => (
            <li key={p.user_id} className={s.person}><Avatar name={p.name} size="sm" /><span>{p.name}</span>
              <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove ${p.name}`} onClick={() => onChange(value.filter((x) => x.user_id !== p.user_id))}>Remove</button></li>
          ))}
        </ul>
      )}
      {value.length < max && (
        <Select id={id} value="" placeholder={people.loading ? "Loading people…" : free.length ? "Add someone…" : "Nobody left to add"} disabled={!free.length}
          options={free.map((p) => ({ value: p.user_id, label: p.name }))}
          onChange={(v) => { const p = free.find((x) => x.user_id === v); if (p) onChange([...value, p]); }} />
      )}
      {people.error && <span role="alert" className="alert-error-text small">Your people could not be loaded. <button type="button" className="btn btn-sm btn-ghost" onClick={people.reload}>Try again</button></span>}
      <span className="hint">{hint ?? (people.data && !people.data.length ? "You can name people you are connected with. Connect with someone first." : "People you are connected with.")}</span>
    </div>
  );
}
