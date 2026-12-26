"use client";
import Link from "next/link";
import { Async, EmptyState } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { State } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { formatDay } from "@/lib/format";
import { seals, type SealView } from "@/lib/api/seals";
import { useApi } from "@/lib/useApi";
import { nextText, ruleText } from "./words";

export function SealState({ x }: { x: SealView }) {
  if (x.can_approve) return <State tone="warn" k="consent">Needs your answer</State>;
  if (x.released) return <State tone="ok" k="open">Open</State>;
  if (x.release_policy) return <State tone="quiet" k="wait">Closed until the rule is met</State>;
  return <State tone="ok" k="seal">Sealed</State>;
}

function Row({ x }: { x: SealView }) {
  const next = nextText(x);
  return (
    <li className={`card ${s.item}`}>
      <Glyph k={x.has_ciphertext ? "storehouse" : "seal"} size="lg" />
      <div className={s.body}>
        <h2 className={s.title}><Link href={`/seals/${encodeURIComponent(x.seal_id)}`}>{x.title || "Untitled seal"}</Link></h2>
        <p className={s.meta}>{x.is_owner ? "Sealed" : `Sealed by ${x.owner_name},`} {formatDay(x.timestamp.at)}{x.has_ciphertext ? " · content kept with Agora" : ""}</p>
        <SealState x={x} />
        {x.release_policy && !x.released && <p className="small flush">{ruleText(x)}</p>}
        {next && !x.released && <p className="small muted flush">{next}</p>}
      </div>
    </li>
  );
}

export function MySeals({ onNew }: { onNew: () => void }) {
  const state = useApi(() => seals.mine(), [], { key: ["seals", "mine"] });
  return (
    <Async state={state} empty={(d) => !d.length} emptyState={
      <EmptyState k="seal" title="No seals yet" text="Seal a file to show later that you had exactly this version at this time." actions={[{ label: "Seal something", onClick: onNew }]} />}>
      {(d) => <ul className={s.list}>{d.map((x) => <Row key={x.seal_id} x={x} />)}</ul>}
    </Async>
  );
}

export function SharedSeals() {
  const state = useApi(() => seals.shared(), [], { key: ["seals", "shared"] });
  return (
    <Async state={state} empty={(d) => !d.length} emptyState={
      <EmptyState k="consent" title="Nothing waits for you" text="When someone names you to approve opening a seal, or a seal opens for you, it shows here." />}>
      {(d) => <ul className={s.list}>{[...d].sort((a, b) => Number(b.can_approve) - Number(a.can_approve)).map((x) => <Row key={x.seal_id} x={x} />)}</ul>}
    </Async>
  );
}
