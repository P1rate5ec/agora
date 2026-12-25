"use client";
// Pick one member by name: your connections first, or anyone found by name. Nobody ever has to know a member id.
import { useEffect, useId, useState, type KeyboardEvent } from "react";
import { requests } from "@/lib/api";
import { search } from "@/lib/api/search";
import { useApi } from "@/lib/useApi";
import { Avatar } from "@/components/kit";
import "@/styles/escrow.css";

export interface Picked { id: string; name: string }

export function PersonPicker({ label, value, onChange, exclude = [], hint, required }: {
  label: string; value: Picked | null; onChange: (p: Picked | null) => void; exclude?: (string | null | undefined)[]; hint?: string; required?: boolean;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [asked, setAsked] = useState("");
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(-1);
  useEffect(() => { const t = setTimeout(() => setAsked(text.trim()), 250); return () => clearTimeout(t); }, [text]);
  const mine = useApi(() => requests.connections().catch(() => []), []);
  const found = useApi(async () => (asked.length < 2 ? null : (await search.queryQuietly(asked, "people", 8))), [asked]);
  const known = (mine.data ?? []).map((c) => ({ id: c.user_id, name: c.display_name, sub: "Connection" }))
    .filter((p) => !asked || p.name.toLowerCase().includes(asked.toLowerCase()));
  const others = (asked.length < 2 ? [] : found.data?.results ?? []).map((r) => ({ id: r.id, name: r.title, sub: r.snippet }));
  const list = [...known, ...others.filter((o) => !known.some((k) => k.id === o.id))].filter((p) => !exclude.includes(p.id)).slice(0, 8);
  const pick = (p: Picked) => { onChange({ id: p.id, name: p.name }); setText(""); setOpen(false); setAt(-1); };

  if (value) {
    return (
      <div className="field" role="group" aria-label={label}>
        <span className="esc-label">{label}</span>
        <div className="esc-picked"><Avatar name={value.name} userId={value.id} size="sm" /><strong>{value.name}</strong>
          <button type="button" className="btn btn-sm btn-ghost" aria-label={`Change ${label.toLowerCase()}`} onClick={() => onChange(null)}>Change</button></div>
        {hint && <span className="small muted">{hint}</span>}
      </div>
    );
  }
  function keys(e: KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      if (list.length) setAt((i) => (e.key === "ArrowDown" ? (i + 1) % list.length : (i <= 0 ? list.length : i) - 1));
    } else if (e.key === "Enter" && open && list[at]) { e.preventDefault(); pick(list[at]!); }
    else if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false); }
  }
  const waiting = found.loading && asked.length >= 2;
  const show = open && (list.length > 0 || asked.length >= 2);
  return (
    <div className="field esc-picker">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="text" role="combobox" autoComplete="off" placeholder="Type a name" value={text} required={required}
        aria-expanded={show} aria-controls={`${id}-l`} aria-autocomplete="list" aria-describedby={hint ? `${id}-h` : undefined}
        aria-activedescendant={show && at >= 0 ? `${id}-${at}` : undefined}
        onChange={(e) => { setText(e.target.value); setOpen(true); setAt(-1); }} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={keys} />
      {show && (
        <ul id={`${id}-l`} role="listbox" aria-label={`${label}: people`} className="esc-options plain">
          {list.map((p, i) => (
            <li key={p.id} id={`${id}-${i}`} role="option" aria-selected={i === at} className="esc-option" onMouseDown={(e) => { e.preventDefault(); pick(p); }}>
              <Avatar name={p.name} userId={p.id} size="sm" /><span className="esc-option-text"><strong>{p.name}</strong><span className="small muted">{p.sub}</span></span>
            </li>
          ))}
          {!list.length && <li className="esc-option small muted" role="presentation">{waiting ? "Searching…" : asked.length < 3 ? "Keep typing the name." : "Nobody found by that name."}</li>}
        </ul>
      )}
      {hint && <span id={`${id}-h`} className="small muted">{hint}</span>}
    </div>
  );
}
