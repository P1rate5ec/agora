"use client";
import { useId, useState } from "react";

/** A read-only value with a Copy button. When the browser refuses, the text is selected and the member is told. */
export function CopyField({ label, value, secret = false }: { label: string; value: string; secret?: boolean }) {
  const id = useId();
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="row connectai-copy">
        <input id={id} type="text" readOnly value={value} spellCheck={false} autoComplete={secret ? "off" : undefined}
          onFocus={(e) => e.currentTarget.select()} />
        <button type="button" className="btn btn-sm" aria-label={`Copy: ${label}`} onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            setState("copied");
            setTimeout(() => setState("idle"), 2000);
          } catch {
            setState("failed");
            (document.getElementById(id) as HTMLInputElement | null)?.select();
          }
        }}>{state === "copied" ? "Copied" : "Copy"}</button>
      </div>
      <p className="small muted" role="status">
        {state === "failed" ? "Could not copy. The text is selected: copy it by hand." : state === "copied" ? "Copied to your clipboard." : ""}
      </p>
    </div>
  );
}
