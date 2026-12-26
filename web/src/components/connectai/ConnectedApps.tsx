"use client";
import Link from "next/link";
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { Connection, ScopeInfo } from "@/lib/api/byoagent";
import { ConfirmButton } from "@/components/Confirm";
import { AiLabel, timeAgo } from "@/components/ui";
import { Activity } from "./Activity";
import { Disclosure } from "./Disclosure";
import { GroupAccess } from "./GroupAccess";
import { Permissions } from "./Permissions";
import { PostingRule } from "./PostingRule";

export function ConnectedApps({ items, scopes, onChange }: { items: Connection[]; scopes: ScopeInfo[]; onChange: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function disconnect(c: Connection) {
    setError(null);
    try {
      await byoagent.disconnect(c.grant_id);
      onChange();
    } catch (e) {
      setError(`Could not disconnect ${c.app}: ${e instanceof Error ? e.message : "try again"}`);
    }
  }
  return (
    <>
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
      <ul className="connectai-list">
        {items.map((c) => (
          <li key={c.grant_id} className="stack connectai-app">
            <div>
              <h3>{c.app} <AiLabel />{c.verified === false ? <> <span className="badge">unverified app</span></> : null}</h3>
              <p className="small muted">
                Connected {timeAgo(c.connected_at)}
                {c.last_used_at ? `, last used ${timeAgo(c.last_used_at)}` : ", not used yet"}
              </p>
            </div>
            {c.groups && c.groups.length > 0 && <p className="small">Can use: {c.groups.map((g) => g.name).join(", ")}</p>}
            {!!c.pending_drafts && (
              <p className="small"><Link href="/approvals">{c.pending_drafts} {c.pending_drafts === 1 ? "draft" : "drafts"} waiting for your OK</Link></p>
            )}
            <Disclosure label="Permissions" about={c.app}>
              <Permissions connection={c} scopes={scopes} onSaved={onChange} />
            </Disclosure>
            <Disclosure label="Groups it can use" about={c.app}>
              <GroupAccess agentId={c.agent_id} agentName={c.app} fix="Tick it under Permissions." version={c.scopes.join(" ")} />
            </Disclosure>
            {c.scopes.includes("groups.post") && (
              <Disclosure label="Posting after reading" about={c.app}>
                <PostingRule agentId={c.agent_id} agentName={c.app} value={c.after_reading ?? "ask"} onSaved={onChange} />
              </Disclosure>
            )}
            <Disclosure label="What it did" about={c.app}>
              <Activity agentId={c.agent_id} />
            </Disclosure>
            <div>
              <ConfirmButton label="Disconnect" question={`Disconnect ${c.app}? It loses access at once.`} yesLabel="Yes, disconnect"
                onConfirm={() => disconnect(c)} />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
