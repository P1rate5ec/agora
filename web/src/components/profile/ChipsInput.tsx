"use client";
import { useId, useState } from "react";

/** Chips input: type and press Enter (or a comma) to add; Backspace on an empty box removes the last chip; each chip
 * has its own remove button. Duplicates (any case) are ignored. `suggestions` feed a native datalist. */
export function ChipsInput({ id, label, hint, value, onChange, max = 30, suggestions, placeholder = "Type and press Enter" }: {
  id: string; label: string; hint?: string; value: string[]; onChange: (v: string[]) => void; max?: number;
  suggestions?: string[]; placeholder?: string;
}) {
  const [draft, setDraft] = useState("");
  const listId = useId();
  const full = value.length >= max;
  function add(raw: string) {
    const next = [...value];
    for (const p of raw.split(",").map((s) => s.trim()).filter(Boolean)) {
      if (!next.some((x) => x.toLowerCase() === p.toLowerCase())) next.push(p);
    }
    onChange(next.slice(0, max));
    setDraft("");
  }
  return (
    <div className="field chips-field">
      <label htmlFor={id}>{label}</label>
      {hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}
      <div className="chips-box">
        {value.length > 0 && (
          <ul className="chips" aria-label={`${label} added`}>
            {value.map((v) => (
              <li key={v} className="chip">
                <span>{v}</span>
                <button type="button" className="chip-x" aria-label={`Remove ${v}`} onClick={() => onChange(value.filter((x) => x !== v))}>×</button>
              </li>
            ))}
          </ul>
        )}
        <input id={id} type="text" value={draft} disabled={full && !draft} enterKeyHint="done"
          aria-describedby={hint ? `${id}-hint` : undefined} list={suggestions?.length ? listId : undefined}
          placeholder={full ? `Up to ${max}` : placeholder}
          onChange={(e) => (e.target.value.includes(",") ? add(e.target.value) : setDraft(e.target.value))}
          onKeyDown={(e) => {
            if (e.key === "Enter") { e.preventDefault(); if (draft.trim()) add(draft); }
            else if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
          }}
          onBlur={() => draft.trim() && add(draft)} />
      </div>
      {suggestions?.length ? <datalist id={listId}>{suggestions.map((s) => <option key={s} value={s} />)}</datalist> : null}
    </div>
  );
}
