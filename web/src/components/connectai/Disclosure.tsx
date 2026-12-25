"use client";
import { useId, useState, type ReactNode } from "react";

/** A button that shows or hides a section; the content is only loaded once it is opened. */
export function Disclosure({ label, about, children }: { label: string; about: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="stack">
      <button type="button" className="btn btn-sm connectai-toggle" aria-expanded={open} aria-controls={id}
        aria-label={`${label}: ${about}`} onClick={() => setOpen(!open)}>
        {label}
      </button>
      <div id={id} hidden={!open}>{open ? children : null}</div>
    </div>
  );
}
