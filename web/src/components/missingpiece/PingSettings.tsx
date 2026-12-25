"use client";
import Link from "next/link";
import { ErrorState, Skeleton, SwitchRow } from "@/components/kit";
import { missingpiece } from "@/lib/api/missingpiece";
import { useApi } from "@/lib/useApi";
import { errText, useAct } from "./common";

export function PingSettings() {
  const state = useApi(() => missingpiece.settings(), []);
  const [busy, act] = useAct();
  if (state.error) return <ErrorState message={errText(new Error(state.error))} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="field" count={2} label="Loading settings" />;
  const s = state.data;
  return (
    <section className="card mp-card" aria-label="When we ask you">
      <SwitchRow label="Ask me when my skills could help" checked={s.pings_enabled} disabled={busy}
        hint="We compare requests with your profile and papers. Off: nobody can ask you here, and no one is told."
        onChange={(e) => { const on = e.target.checked; void act(async () => state.setData(await missingpiece.setPings(on)), on ? "You can be asked again." : "We will not ask you."); }} />
      <p className="mp-text">At most {s.weekly_limit} questions a week, whoever asks. This week: {s.asked_this_week}.</p>
      <p className="small muted">People you blocked or muted cannot reach you here, and requests with your <Link href="/settings">muted words</Link> are left out. AI agents cannot answer for you.</p>
    </section>
  );
}
