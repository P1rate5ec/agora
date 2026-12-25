"use client";
import { useId } from "react";
import type { GroupMember } from "@/lib/api/groups";
import { Select } from "@/components/kit";
import type { Split } from "./api";

export interface SplitDraft { mode: Split["mode"]; payer: string; parts: Record<string, string> }
export const draftOf = (s: Split | undefined, me: string): SplitDraft => ({
  mode: s?.mode ?? "equal", payer: s?.payer_id ?? me, parts: Object.fromEntries(Object.entries(s?.shares ?? {}).map(([k, v]) => [k, String(v)])),
});

/** The split to send, or a sentence saying what is missing. */
export function splitOf(d: SplitDraft): Split | string {
  if (d.mode === "one_payer") return d.payer ? { mode: "one_payer", payer_id: d.payer } : "Choose who pays";
  if (d.mode !== "custom") return { mode: d.mode };
  const shares: Record<string, number> = {};
  for (const [k, v] of Object.entries(d.parts)) {
    if (!v.trim()) continue;
    if (!/^\d{1,6}$/.test(v.trim())) return "Parts must be whole numbers";
    if (Number(v) > 0) shares[k] = Number(v);
  }
  return Object.keys(shares).length ? { mode: "custom", shares } : "Give at least one person a part";
}

export function SplitFields({ value, onChange, members, usage = false }: { value: SplitDraft; onChange: (d: SplitDraft) => void; members: GroupMember[]; usage?: boolean }) {
  const id = useId();
  const total = Object.values(value.parts).reduce((n, v) => n + (Number(v) || 0), 0);
  const modes: [Split["mode"], string, string][] = [
    ["equal", "Equal parts", "Everyone pays the same."],
    ["one_payer", "One person pays", "For example the person with the grant."],
    ["custom", "Custom parts", "You decide who pays how much."],
    ...(usage ? [["usage", "By use", "Follows the usage an admin records below."] as [Split["mode"], string, string]] : []),
  ];
  return (
    <div className="stack">
      <fieldset className="ws-choice">
        <legend className="small muted">Who should pay what</legend>
        {modes.map(([k, label, hint]) => (
          <label key={k}><input type="radio" name={`${id}-mode`} checked={value.mode === k} onChange={() => onChange({ ...value, mode: k })} />
            <span><strong>{label}</strong><br /><span className="small muted">{hint}</span></span></label>
        ))}
      </fieldset>
      {value.mode === "one_payer" && (
        <div className="field"><label htmlFor={`${id}-payer`}>Who pays</label>
          <Select id={`${id}-payer`} value={value.payer} onChange={(v) => onChange({ ...value, payer: v })} options={members.map((m) => ({ value: m.user_id, label: m.display_name }))} /></div>
      )}
      {value.mode === "custom" && (
        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="small muted ws-legend">Parts per person. With 2 and 1, the first person pays two thirds.</legend>
          {members.map((m) => (
            <div key={m.user_id} className="spread">
              <label htmlFor={`${id}-${m.user_id}`}>{m.display_name}</label>
              <span className="row">
                <span className="small muted">{total > 0 ? `${Math.round(((Number(value.parts[m.user_id]) || 0) / total) * 100)}%` : ""}</span>
                <input id={`${id}-${m.user_id}`} className="ws-amount" type="number" min={0} max={999999} step={1} inputMode="numeric"
                  value={value.parts[m.user_id] ?? ""} onChange={(ev) => onChange({ ...value, parts: { ...value.parts, [m.user_id]: ev.target.value } })} />
              </span>
            </div>
          ))}
        </fieldset>
      )}
    </div>
  );
}
