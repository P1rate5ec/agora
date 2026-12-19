"use client";
// Manage group > Reputation in this group: whether help and work inside the group counts towards members' reputation.
// On by default; an admin can switch it off for a group that wants no points (services/agora/modules/reputation).
import { useState } from "react";
import { reputation } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { ErrorState, Skeleton, SwitchRow, toast } from "@/components/kit";

export function GroupRecognition({ groupId }: { groupId: string }) {
  const state = useApi(() => reputation.groupRecognition(groupId), [groupId]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (state.error) return <ErrorState compact message="Could not load this setting." onRetry={state.reload} />;
  if (state.loading || !state.data) return <Skeleton variant="line" count={2} />;
  const on = state.data.recognition_enabled;
  async function set(enabled: boolean) {
    setBusy(true);
    setErr(null);
    try {
      state.setData(await reputation.setGroupRecognition(groupId, enabled));
      toast({ message: enabled ? "Reputation counts in this group" : "Reputation is off in this group", tone: "success" });
    } catch {
      setErr("Could not save. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack">
      <SwitchRow label="Count reputation in this group" checked={on} disabled={busy} onChange={(e) => void set(e.target.checked)}
        hint="When on, confirmed help and awards given here add to members' reputation. When off, nothing in this group earns points. Points already earned stay." />
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </div>
  );
}
