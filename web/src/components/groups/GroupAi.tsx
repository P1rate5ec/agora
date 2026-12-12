"use client";
// A group's AI policy (agents module only): the admin form (Manage group > AI policy) and the consent prompt every
// member sees on the group page while AI may take part.
import Link from "next/link";
import { useState } from "react";
import { agents, groups } from "@/lib/api";
import type { AiPolicy } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { AiPolicyOptIns } from "@/components/AiPolicyOptIns";
import "@/styles/chats.css";

export function AiPolicyForm({ groupId, initial, canEdit, onSaved }: {
  groupId: string; initial: AiPolicy; canEdit: boolean; onSaved?: (p: AiPolicy) => void;
}) {
  const [p, setP] = useState<AiPolicy>(initial);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await groups.setAiPolicy(groupId, p);
      setMsg({ ok: true, text: "AI policy saved." });
      onSaved?.(p);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not save" });
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="stack" onSubmit={save} aria-label="AI policy">
      <p className="small muted flush">AI agents are always labelled and never act for a person without approval.</p>
      <AiPolicyOptIns idPrefix="ai" value={p} onChange={setP} disabled={!canEdit} />
      {initial !== "humans_only" && <AiConsentPrompt />}
      {canEdit ? <div className="row"><button className="btn btn-primary" type="submit" disabled={busy}>Save policy</button></div>
        : <p className="small muted">Only group admins can change this.</p>}
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small muted" : "small alert-error"}>{msg.text}</p>}
    </form>
  );
}

/** Review safety #5: joining a group that allows AI is not consent. AI reads a member's messages only after they
 * turn AI features on themselves, so members who have not are told here and pointed to the switch. */
export function AiConsentPrompt() {
  const st = useApi(() => agents.settings(), []);  // not cached: reflects a change made in Settings
  if (st.loading || st.error || !st.data || st.data.ai_opt_in) return null;
  return (
    <p className="small muted" data-testid="ai-consent-prompt">
      AI in this group does not read your messages, because you have not turned AI features on.{" "}
      <Link href="/settings/feed#ai-h">Turn AI features on in Settings</Link> if you want it to.
    </p>
  );
}
