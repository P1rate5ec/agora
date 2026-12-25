"use client";
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { Connection, ScopeInfo } from "@/lib/api/byoagent";
import { PermissionBoxes } from "./PermissionBoxes";

/** Change what a connected app may do, without connecting it again. */
export function Permissions({ connection, scopes, onSaved }: { connection: Connection; scopes: ScopeInfo[]; onSaved: () => void }) {
  const [chosen, setChosen] = useState<Set<string>>(() => new Set(connection.scopes));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ error: boolean; text: string } | null>(null);
  const changed = chosen.size !== connection.scopes.length || connection.scopes.some((s) => !chosen.has(s));
  return (
    <form className="stack" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      setMessage(null);
      try {
        await byoagent.setPermissions(connection.grant_id, [...chosen]);
        setMessage({ error: false, text: "Saved. It applies at once." });
        onSaved();
      } catch (err) {
        setMessage({ error: true, text: err instanceof Error ? err.message : "Could not save. Try again." });
      } finally {
        setBusy(false);
      }
    }}>
      <PermissionBoxes legend={`What ${connection.app} may do`} scopes={scopes} chosen={chosen} onChange={(n) => { setChosen(n); setMessage(null); }} />
      {chosen.size === 0 && <p className="small muted">To take everything away, use Disconnect.</p>}
      <div><button type="submit" className="btn btn-sm btn-primary" disabled={busy || !changed || chosen.size === 0}>Save permissions</button></div>
      {message && <p role={message.error ? "alert" : "status"} className={message.error ? "alert alert-error small" : "small muted"}>{message.text}</p>}
    </form>
  );
}
