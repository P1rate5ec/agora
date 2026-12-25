"use client";
import { ErrorLine, fileName, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { Async } from "@/components/ui";
import { titles, type TrailLine } from "@/lib/api/ipregistry";
import { download } from "@/lib/browserCrypto";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { trailText } from "./words";

/** Logged work: the day its author wrote down, when it is not the day it was logged. */
const stated = (l: TrailLine) => { const d = l.ref?.stated_date; return typeof d === "string" && d.slice(0, 10) !== l.at.slice(0, 10) ? d : null; };

/** What happened, in order. `stamp` changes when the item does, so the list is fetched again. */
export function TrailView({ id, title, stamp, canExport, titlesOn }: { id: string; title: string; stamp: string | number; canExport: boolean; titlesOn: boolean }) {
  const state = useApi(() => (titlesOn ? titles.trail(id) : Promise.resolve(null)), [id, stamp, titlesOn]);
  const { busy, error, run } = useAct();
  if (!titlesOn) return null;
  return (
    <section className="card stack" aria-label="What happened when">
      <h2 className="flush">What happened when</h2>
      <Async state={state} skeleton="line">{(d) => d && (<>
        <ul className={s.timeline}>{d.trail.map((l, i) => <li key={i}>{trailText(l, d.people)} <span className={s.meta}>{formatDay(l.at)}{stated(l) ? `, dated ${formatDay(stated(l)!)} by its author` : ""}</span></li>)}</ul>
        <p className="small muted flush">A time shows that a file existed unchanged by then. It does not show who made it or who owns it.</p></>)}</Async>
      <ErrorLine text={error} />
      {canExport && <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => download(new Blob([JSON.stringify(await titles.trailExport(id), null, 2)], { type: "application/json" }), fileName(title, "-timeline.json")))}>Download with all proofs</button></div>}
    </section>
  );
}
