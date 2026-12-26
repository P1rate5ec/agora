"use client";
import { useMemo } from "react";
import { FLAG_LABEL, NEUTRAL, findIdentifying, neutralise } from "@/lib/outsideear/identifying";

const SHOWN = 8;

/** Lists details that could identify someone, as the member types, with a button to replace each. Works in the browser:
 * nothing is sent for this check. */
export function IdentifyingHelper({ text, known, onChange }: { text: string; known: string[]; onChange: (t: string) => void }) {
  const flags = useMemo(() => findIdentifying(text, known), [text, known]);
  return (
    <div role="status" aria-live="polite">
      {flags.length > 0 && (
        <div className="oe-flags">
          <p className="small"><strong>{flags.length === 1 ? "One detail" : `${flags.length} details`} could identify you or someone else.</strong> Checked on this device only.</p>
          <ul className="oe-items small">
            {flags.slice(0, SHOWN).map((f) => (
              <li key={`${f.start}-${f.text}`}>
                <span><q>{f.text}</q>: {FLAG_LABEL[f.kind]}</span>
                <button type="button" className="btn btn-sm" aria-label={`Replace ${f.text} with ${NEUTRAL[f.kind]}`} onClick={() => onChange(neutralise(text, f))}>
                  Use &ldquo;{NEUTRAL[f.kind]}&rdquo;
                </button>
              </li>
            ))}
          </ul>
          {flags.length > SHOWN && <p className="small muted">and {flags.length - SHOWN} more below these</p>}
        </div>
      )}
    </div>
  );
}
