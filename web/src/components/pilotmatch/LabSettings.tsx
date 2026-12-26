"use client";
import { useState } from "react";
import { CardTitle, EmptyState, ErrorState, Select, Skeleton, SwitchRow } from "@/components/kit";
import { errText, useAct } from "@/components/missingpiece/common";
import { StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { pilotmatch, type Lab, type PilotVerdict } from "@/lib/api/pilotmatch";
import { useApi } from "@/lib/useApi";
import { PILOT_OUTCOMES } from "./Terms";

/** Groups the member runs: whether pilots may be offered, and how many a month. */
export function LabSettings() {
  const state = useApi(() => pilotmatch.labs(), []);
  if (state.error) return <ErrorState message={errText(new Error(state.error))} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="card" count={2} label="Loading your groups" />;
  if (!state.data.length) return <EmptyState glyph="group" title="You do not run a group" text="Only a group's admin can say that it wants pilots." actions={[{ label: "See your groups", href: "/chats" }]} />;
  return <ul className="mp-list" aria-label="Your groups">{state.data.map((l) => <li key={l.group_id}><LabRow lab={l} /></li>)}</ul>;
}

function LabRow({ lab }: { lab: Lab }) {
  const [l, setL] = useState(lab);
  const [busy, act] = useAct();
  const save = (enabled: boolean, cap: number) => void act(async () => setL({ ...l, ...(await pilotmatch.setLab(l.group_id, enabled, cap)) }),
    enabled ? `${l.name} can get up to ${cap} a month.` : `${l.name} gets no new pilots.`);
  const id = `pm-cap-${l.group_id}`;
  return (
    <section className="card mp-card" aria-label={l.name}>
      <CardTitle as="h2">{l.name}</CardTitle>
      <SwitchRow label="Offer us tools to try" hint="Makers never see who is in the group, and see its name only after you say yes to a pilot."
        checked={l.enabled} disabled={busy} onChange={(e) => save(e.target.checked, l.monthly_cap || 1)} />
      {l.enabled && <div className="field"><label htmlFor={id}>At most this many a month</label>
        <Select id={id} value={String(l.monthly_cap)} disabled={busy} onChange={(v) => save(true, Number(v))} options={Array.from({ length: 10 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }))} /></div>}
    </section>
  );
}

export function VerdictCard({ v }: { v: PilotVerdict }) {
  return (
    <article className="card mp-card">
      <div className="mp-card-head"><CardTitle as="h2">{v.title}</CardTitle><StatusTag status={v.outcome} label={PILOT_OUTCOMES[v.outcome]} /></div>
      <p className="mp-text">“{v.verdict}”</p>
      <p className="mp-meta">{v.lab}{v.field && ` · ${v.field}`} · <When at={v.at} /></p>
    </article>
  );
}
