"use client";
import { useState, type ReactNode } from "react";

/** The note about patents and the box to tick, shown before anything becomes public. The server asks for the same yes. */
export function PublicNote({ warning, checked, onChange, label = "I have read this. Make it public", title = "Before this becomes public" }: {
  warning: string; checked: boolean; onChange: (yes: boolean) => void; label?: string; title?: string;
}) {
  return (
    <div className="alert alert-warning stack" role="note" aria-label={title}>
      <strong>{title}</strong>
      <p style={{ margin: 0 }}>{warning}</p>
      <label className="check"><input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /> <span>{label}</span></label>
    </div>
  );
}

/** A button that opens the note first; `onYes` runs only after the box is ticked and the second button pressed. */
export function PublishButton({ label, yesLabel, warning, busy, onYes, className = "btn btn-primary", children }: {
  label: string; yesLabel: string; warning: string; busy?: boolean; onYes: () => Promise<unknown>; className?: string; children?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [read, setRead] = useState(false);
  if (!open) return <button type="button" className={className} disabled={busy} onClick={() => { setRead(false); setOpen(true); }}>{label}</button>;
  return (
    <div className="stack" style={{ flexBasis: "100%" }}>
      <PublicNote warning={warning} checked={read} onChange={setRead} />
      {children}
      <div className="row"><button type="button" className="btn btn-primary" disabled={!read || busy} onClick={() => void onYes().then(() => setOpen(false))}>{busy ? "Working…" : yesLabel}</button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => setOpen(false)}>Not now</button></div>
    </div>
  );
}
