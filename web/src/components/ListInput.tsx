"use client";
import { useEffect, useRef, useState } from "react";

/** How long after leaving the field a new chip may wait at most before it shows. */
const SETTLE_MS = 400;

/** Comma- or Enter-separated list editor with removable chips.
 * Tapping something else while a word is still in the field adds that word. The parent gets it at once, but the new chip
 * is drawn only when the tap is over: drawn on blur it pushes the page down between press and release, and the browser
 * then drops the click on whatever was tapped. */
export function ListInput({ id, label, hint, value, onChange, max = 30 }: {
  id: string; label: string; hint?: string; value: string[]; onChange: (v: string[]) => void; max?: number;
}) {
  const [draft, setDraft] = useState("");
  const [held, setHeld] = useState<{ chips: string[]; text: string } | null>(null);  // what stays on screen for now
  const pressed = useRef(false);
  useEffect(() => {
    const down = () => { pressed.current = true; };
    const up = () => { pressed.current = false; };
    window.addEventListener("pointerdown", down, true);
    for (const t of ["pointerup", "pointercancel"]) window.addEventListener(t, up, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      for (const t of ["pointerup", "pointercancel"]) window.removeEventListener(t, up, true);
    };
  }, []);
  useEffect(() => {
    if (!held) return;
    let timer = 0;
    const show = () => setHeld(null);
    const soon = () => { window.clearTimeout(timer); timer = window.setTimeout(show, SETTLE_MS); };
    // The click comes right after the release; a press that becomes a scroll or a drag has none, so the timer ends it.
    window.addEventListener("click", show);
    for (const t of ["pointerup", "pointercancel"]) window.addEventListener(t, soon);
    if (!pressed.current) soon();
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("click", show);
      for (const t of ["pointerup", "pointercancel"]) window.removeEventListener(t, soon);
    };
  }, [held]);
  function add(raw: string) {
    const parts = raw.split(",").map((s) => s.trim()).filter(Boolean);
    const next = [...value];
    for (const p of parts) if (!next.some((x) => x.toLowerCase() === p.toLowerCase())) next.push(p);
    onChange(next.slice(0, max));
    setDraft("");
  }
  const chips = held?.chips ?? value;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}
      <input
        id={id} type="text" value={held?.text ?? draft} aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(e) => { setHeld(null); setDraft(e.target.value); }}
        onFocus={() => setHeld(null)}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(draft); } }}
        onBlur={() => { if (draft) { setHeld({ chips: value, text: draft }); add(draft); } }}
        placeholder="Type and press Enter"
      />
      {chips.length > 0 && (
        <ul className="row" aria-label={`${label} added`} style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {chips.map((v) => (
            <li key={v} className="tag">
              {v}{" "}
              <button type="button" className="btn-ghost" style={{ border: 0, background: "none", cursor: "pointer", color: "inherit" }}
                aria-label={`Remove ${v}`} onClick={() => onChange(value.filter((x) => x !== v))}>×</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
