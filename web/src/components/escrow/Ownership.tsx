"use client";
// Registered work in a deal. A deal never changes who owns something unless the signed terms say so and say how much.
import Link from "next/link";
import { useId } from "react";
import type { Deal } from "@/lib/api/escrow";
import { titles, type Title } from "@/lib/api/ipregistry";
import { useApi } from "@/lib/useApi";
import { Fact } from "./parts";
import type { TermsDraft } from "./termsDraft";
import { percent } from "./words";

const shareOf = (t: Title, who?: string) => t.owners.filter((o) => o.user_id === who).reduce((s, o) => s + o.share_bps, 0);
const href = (id: string) => `/ip-registry/titles/${encodeURIComponent(id)}`;

/** Names of the works a deal is about. One the viewer may not open is shown without its name. */
function useNames(ids: string[]) {
  return useApi(() => Promise.all(ids.map((id) => titles.get(id).then((t) => ({ id, name: t.title }), () => ({ id, name: null })))), [ids.join("|")]);
}
function Works({ ids }: { ids: string[] }) {
  const q = useNames(ids);
  const rows = q.data ?? ids.map((id) => ({ id, name: null }));
  return <>{rows.map((r, i) => <span key={r.id}>{i > 0 && ", "}{r.name ? <Link href={href(r.id)}>{r.name}</Link> : "a registered work"}</span>)}</>;
}

export function OwnershipFields({ t, set, seller, sellerId }: { t: TermsDraft; set: (t: TermsDraft) => void; /** The person writing is the seller. */ seller: boolean; sellerId?: string }) {
  const id = useId();
  const mine = useApi(() => (seller ? titles.mine().then((r) => r.titles) : Promise.resolve([])), [seller]);
  const on = t.transfer;
  const can = (mine.data ?? []).filter((x) => shareOf(x, sellerId) > 0 && x.status !== "disputed");
  const gone = t.titles.filter((x) => !can.some((c) => c.id === x));
  const pick = (x: string, yes: boolean) => set({ ...t, titles: yes ? [...t.titles, x] : t.titles.filter((y) => y !== x) });
  return (
    <fieldset className="esc-ms"><legend>Ownership of registered work</legend>
      <p className="small muted flush">A deal does not change who owns anything. If the seller also hands over ownership of a work in the IP registry, say so here; it happens after the last payment, and both of you sign it with the other terms.</p>
      <label className="check"><input type="checkbox" checked={on} disabled={!seller && !on} onChange={(e) => set({ ...t, transfer: e.target.checked })} /> The seller&apos;s ownership share passes to the buyer</label>
      {!seller && !on && <p className="small muted flush">The seller adds this: they choose the work from their own titles when they read the terms.</p>}
      {on && (
        <>
          {seller && mine.data && !can.length && <p className="small flush">You have no title you could hand over. <Link href="/ip-registry">Open the IP registry</Link></p>}
          {seller && can.length > 0 && (
            <div role="group" aria-label="Works whose ownership changes hands" className="stack">
              {can.map((x) => <label key={x.id} className="check"><input type="checkbox" checked={t.titles.includes(x.id)} onChange={(e) => pick(x.id, e.target.checked)} /> <span>{x.title} <span className="small muted">(you own {percent(shareOf(x, sellerId))})</span></span></label>)}
            </div>
          )}
          {!!gone.length && (!seller || mine.data) && <p className="small flush">Named in the terms: <Works ids={gone} /> {seller && <button type="button" className="btn btn-sm btn-ghost" onClick={() => set({ ...t, titles: t.titles.filter((x) => !gone.includes(x)) })}>Take out</button>}</p>}
          <div className="field"><label htmlFor={`${id}-s`}>Share of the whole work that passes to the buyer, in %</label>
            <input id={`${id}-s`} type="text" inputMode="decimal" autoComplete="off" value={t.share} aria-describedby={`${id}-h`} onChange={(e) => set({ ...t, share: e.target.value })} />
            <span id={`${id}-h`} className="small muted">For example 50. The seller must own at least this much of each work named.</span></div>
        </>
      )}
    </fieldset>
  );
}

/** The signed sentence; nothing is shown when the deal has nothing to do with registered work. */
export function OwnershipFact({ deal }: { deal: Deal }) {
  const l = deal.card?.licence, ids = l?.ipregistry_record_ids ?? [];
  if (!ids.length) return null;
  return (
    <Fact k="Ownership">{l?.transfer_share_bps
      ? <><strong>{percent(l.transfer_share_bps)}</strong> of <Works ids={ids} /> passes from the seller to the buyer after the last payment.</>
      : <>Stays as it is. The deal is about <Works ids={ids} />.</>}</Fact>
  );
}
