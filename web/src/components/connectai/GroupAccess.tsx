"use client";
// Which of the member's groups one AI may use, chosen by group name. Each change is saved at once. The server
// enforces the group's own AI setting on every call; this screen only offers what the group allows.
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { AgentGroup, AgentGroups } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";

const LEVELS = [
  { key: "read", label: "Read", needs: "groups.read" },
  { key: "draft", label: "Draft", needs: "drafts.write" },
  { key: "post", label: "Post", needs: "groups.post" },
] as const;

export function GroupAccess({ agentId, agentName, fix, version = "" }: {
  agentId: string; agentName: string;
  /** How the member gives a missing permission, e.g. "Tick it under Permissions." */
  fix: string;
  /** Changes when the AI's permissions change, so the list is read again. */
  version?: string;
}) {
  const data = useApi(() => byoagent.agentGroups(agentId), [agentId, version]);
  return (
    <div className="stack">
      <p className="small muted">
        {agentName} can use no group until you choose one here. Drafts wait for your OK. Posts go out without asking, labelled as AI, except in the hour after it read what other people wrote: then they wait for your OK too.
        Group admins are told.
      </p>
      <Async state={data} empty={(d) => d.groups.length === 0}
        emptyState={<p className="small muted">You are not in a group yet.</p>}>
        {(d) => <GroupList agentId={agentId} agentName={agentName} fix={fix} data={d} save={(next) => data.setData(next)} />}
      </Async>
    </div>
  );
}

function GroupList({ agentId, agentName, fix, data, save }: {
  agentId: string; agentName: string; fix: string; data: AgentGroups; save: (d: AgentGroups) => void;
}) {
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ error: boolean; text: string } | null>(null);
  const shown = data.groups.filter((g) => g.name.toLowerCase().includes(filter.trim().toLowerCase()));
  const missing = LEVELS.filter((l) => data.groups.some((g) => g.needs_permission.includes(l.needs)));

  async function change(group: AgentGroup, key: string, on: boolean) {
    // The server takes the whole set at once; boxes a group no longer allows are not sent back.
    const list = data.groups.map((g) => {
      const next = new Set(g.granted);
      if (g.group_id === group.group_id) { if (on) next.add(key); else next.delete(key); }
      return { group_id: g.group_id, scopes: [...next].filter((s) => g.allowed.includes(s)) };
    }).filter((g) => g.scopes.length > 0);
    setBusy(true);
    setMessage(null);
    // The box follows the tap at once; a refusal puts the old state back.
    save({ ...data, groups: data.groups.map((g) => ({ ...g, granted: list.find((x) => x.group_id === g.group_id)?.scopes ?? [] })) });
    try {
      save(await byoagent.setAgentGroups(agentId, list));
      setMessage({ error: false, text: `Saved for ${group.name}.` });
    } catch (e) {
      save(data);
      setMessage({ error: true, text: e instanceof Error ? e.message : "Could not save. Try again." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {data.groups.length > 6 && (
        <div className="field">
          <label htmlFor={`gf-${agentId}`}>Find a group</label>
          <input id={`gf-${agentId}`} type="search" value={filter} onChange={(e) => setFilter(e.target.value)} />
        </div>
      )}
      <ul className="connectai-list">
        {shown.map((g) => (
          <li key={g.group_id}>
            <fieldset className="connectai-group" disabled={busy}>
              <legend>{g.name}</legend>
              {g.allowed.length === 0 ? (
                <p className="small muted">{g.note || "This group allows people only. No AI can use it."}</p>
              ) : (
                <>
                  <div className="connectai-levels">
                    {LEVELS.map((l) => {
                      const blocked = !g.allowed.includes(l.key);
                      return (
                        <label key={l.key} className="check">
                          <input type="checkbox" checked={!blocked && g.granted.includes(l.key)} disabled={blocked}
                            onChange={(e) => void change(g, l.key, e.target.checked)} />
                          <span>{l.label}{blocked ? <span className="muted small"> (the group does not allow it)</span> : null}</span>
                        </label>
                      );
                    })}
                  </div>
                  {g.note && <p className="small muted">{g.note}</p>}
                </>
              )}
            </fieldset>
          </li>
        ))}
      </ul>
      {missing.length > 0 && (
        <p className="small muted">
          {agentName} does not have permission to {missing.map((l) => l.label.toLowerCase()).join(" or ")} yet, so ticking those
          boxes does nothing until it does. {fix}
        </p>
      )}
      {message && <p role={message.error ? "alert" : "status"} className={message.error ? "alert alert-error small" : "small muted"}>{message.text}</p>}
    </>
  );
}
