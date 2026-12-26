"use client";
import { vault } from "@/lib/api/vault";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { Async } from "@/components/ui";

const WHAT: Record<string, string> = {
  view: "opened it",
  denied_expired: "tried to open it after the time limit",
  denied_revoked: "tried to open it after you stopped sharing",
  denied_unavailable: "tried to open it but is no longer allowed to",
};

/** Every time the encrypted copy was sent to someone's device, or refused. */
export function EntryHistory({ entryId }: { entryId: string }) {
  const log = useApi(() => vault.accessLog(entryId), [entryId]);
  return (
    <div className="stack">
      <Async state={log} skeleton="line" empty={(d) => d.length === 0} emptyState={<p className="small muted">Nobody has opened this entry.</p>}>
        {(rows) => (
          <ul className="vault-rows small" aria-label="Access history">
            {rows.slice().reverse().map((r, i) => (
              <li key={`${r.at}-${i}`} className="spread"><span>{r.name || "Someone no longer on Agora"} {WHAT[r.action] ?? "tried to open it"}</span><span className="muted">{formatAbsolute(r.at)}</span></li>
            ))}
          </ul>
        )}
      </Async>
      <p className="small muted">&quot;Opened&quot; means the encrypted copy was sent to their device. Agora cannot see whether they read it, or kept a copy.</p>
    </div>
  );
}
