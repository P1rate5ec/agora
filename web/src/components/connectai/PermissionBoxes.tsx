"use client";
import type { ScopeInfo } from "@/lib/api/byoagent";
import { isSensitive } from "./words";

/** Permissions as plain-language checkboxes; sensitive ones are marked. */
export function PermissionBoxes({ legend, scopes, chosen, onChange }: {
  legend: string; scopes: ScopeInfo[]; chosen: Set<string>; onChange: (next: Set<string>) => void;
}) {
  return (
    <fieldset className="connectai-group">
      <legend>{legend}</legend>
      {scopes.map((s) => (
        <label key={s.scope} className="check connectai-check">
          <input type="checkbox" checked={chosen.has(s.scope)} onChange={(e) => {
            const next = new Set(chosen);
            if (e.target.checked) next.add(s.scope); else next.delete(s.scope);
            onChange(next);
          }} />
          <span>{isSensitive(s) && <span className="tag">Sensitive</span>} {s.label && <strong>{s.label}. </strong>}{s.text}{s.granted_before ? <span className="muted small"> (you allowed this before)</span> : null}</span>
        </label>
      ))}
    </fieldset>
  );
}
