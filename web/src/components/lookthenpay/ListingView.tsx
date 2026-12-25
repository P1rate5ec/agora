"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, EmptyState } from "@/components/kit";
import { Async, PageHeader } from "@/components/ui";
import { lookThenPay, type Listing } from "@/lib/api/lookthenpay";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { Facts, fileSize, money, NextStep, Person, Problem, ReportButton, Steps, useAction, One } from "@/components/deals/parts";
import { ClaimList } from "./ClaimList";
import { PurchaseCard } from "./ListingCards";
import { KIND_WORDS } from "./words";
import { FORMAT_WORDS } from "./claims";

const BACK = { href: "/look-then-pay", label: "Look Then Pay" };

function BuyBox({ l, onStale }: { l: Listing; onStale: () => void }) {
  const router = useRouter();
  const a = useAction();
  const price = money(l.price_minor, l.currency);
  if (l.my_purchase_id) {
    return (
      <NextStep tone="turn" glyph="wait" title="You have started to buy this" text="Open your purchase to see where it stands.">
        <div><Link className="btn btn-primary" href={`/look-then-pay/purchases/${encodeURIComponent(l.my_purchase_id)}`}>Open my purchase</Link></div>
      </NextStep>
    );
  }
  return (
    <section className="card stack" aria-label="Buy">
      <p style={{ margin: 0 }}><span className="deal-price deal-price-lg">{price}</span></p>
      <p className="small" style={{ margin: 0 }}>You pay nothing now. First the seller hands over the file, locked. Then you pay, and every claim is checked. The seller is paid only if all of them pass; otherwise you get your money back.</p>
      <Problem error={a.error} />
      {a.error && /changed this listing/.test(a.error) && <div><button type="button" className="btn btn-sm" onClick={() => { a.setError(null); onStale(); }}>Show the new version</button></div>}
      <div><button type="button" className="btn btn-primary" disabled={a.busy} onClick={() => void a.run(async () => {
        const p = await lookThenPay.buy(l.id, l.revision);
        router.push(`/look-then-pay/purchases/${encodeURIComponent(p.id)}`);
      })}>{a.busy ? "Starting…" : "Ask for the file"}</button></div>
    </section>
  );
}

function OwnerBox({ l, onChange }: { l: Listing; onChange: () => void }) {
  const router = useRouter();
  const a = useAction();
  const listed = l.state === "listed";
  return (
    <section className="card stack" aria-label="Manage this listing">
      <CardTitle as="h2">Your listing</CardTitle>
      <p className="small" style={{ margin: 0 }}>{listed ? "Members can find and buy this file." : "Only you can see this. Sales already started go on."}</p>
      <div className="row">
        <Link className="btn btn-sm" href={`/look-then-pay/${encodeURIComponent(l.id)}/edit`}>Edit</Link>
        {listed
          ? <ConfirmButton label="Take off the market" danger={false} yesLabel="Take it off" question="Buyers who are still waiting for the file are told that it is cancelled. Sales where the file is handed over go on."
              onConfirm={async () => { if (await a.run(() => lookThenPay.withdraw(l.id))) onChange(); }} />
          : <button type="button" className="btn btn-sm" disabled={a.busy} onClick={() => void a.run(() => lookThenPay.relist(l.id)).then((good) => good && onChange())}>List it again</button>}
        <ConfirmButton label="Delete" yesLabel="Delete" question="Delete this listing for good? This cannot be undone."
          onConfirm={async () => { if (await a.run(() => lookThenPay.remove(l.id))) router.replace("/look-then-pay?tab=selling"); }} />
      </div>
      <Problem error={a.error} />
    </section>
  );
}

function SalesOf({ id }: { id: string }) {
  const state = useApi(() => lookThenPay.purchases({ role: "seller", listing_id: id }), [id]);
  return (
    <section className="card stack" aria-label="Sales of this file">
      <CardTitle as="h2">Sales of this file</CardTitle>
      <Async state={state} empty={(d) => d.items.length === 0} emptyState={<EmptyState compact glyph="wait" title="Nobody has asked for it yet" />}>
        {(d) => <ul className="deal-list">{d.items.map((p) => <li key={p.id}><PurchaseCard p={p} /></li>)}</ul>}
      </Async>
    </section>
  );
}

export function ListingView({ id }: { id: string }) {
  const state = useApi(() => lookThenPay.listing(id), [id]);
  const l = state.data;
  return (
    <>
      <PageHeader title={l?.title ?? "Listing"} back={BACK} showTitleOnPhone actions={l && !l.mine ? <ReportButton what="this listing" send={(r, d) => lookThenPay.report(id, r, d)} /> : undefined} />
      <One state={state} title="This listing is not here" back={{ href: "/look-then-pay", label: "Look at other files" }}>
        {(d) => (
          <div className="deal-cols">
            <div className="stack">
              <section className="card stack" aria-label="About this file">
                {d.descriptor.description ? <p className="deal-text" style={{ margin: 0 }}>{d.descriptor.description}</p> : <p className="muted" style={{ margin: 0 }}>The seller has not written a description.</p>}
              </section>
              <section className="card stack" aria-label="What is checked">
                <CardTitle as="h2">What is checked before the seller is paid</CardTitle>
                <ClaimList claims={d.assertions} />
                <p className="small muted" style={{ margin: 0 }}>A fixed script opens the file in a sealed room and answers only pass or fail for each claim. It does not judge whether the seller has the rights to the file, or anything these claims do not say.</p>
              </section>
              {d.mine && <SalesOf id={id} />}
            </div>
            <div className="stack">
              {d.mine ? <OwnerBox l={d} onChange={state.reload} /> : <BuyBox l={d} onStale={state.reload} />}
              <section className="card stack" aria-label="Details">
                <Facts items={[
                  ["Seller", d.mine ? null : <Person key="s" id={d.seller_id} />], ["Price", d.mine ? money(d.price_minor, d.currency) : null],
                  ["Kind", KIND_WORDS[d.descriptor.kind ?? "dataset"]], ["File", [d.descriptor.file_name, d.descriptor.format ? FORMAT_WORDS[d.descriptor.format] ?? d.descriptor.format : "", d.descriptor.file_size ? fileSize(d.descriptor.file_size) : ""].filter(Boolean).join(" · ")],
                  ["What you may do with it", d.descriptor.licence || "The seller has not said. Ask before you buy."], ["Listed", d.created_at ? formatDay(d.created_at) : ""],
                ]} />
              </section>
              {!d.mine && !d.my_purchase_id && (
                <section className="card stack" aria-label="How it works">
                  <CardTitle as="h2">How it works</CardTitle>
                  <Steps label="Steps of a purchase" items={["You ask for the file", "The seller hands it over, locked", "You pay by card", "The claims are checked", "You get the file and the seller is paid, or you get your money back"].map((label, i) => ({ label, state: i === 0 ? "now" : "ahead" }))} />
                </section>
              )}
            </div>
          </div>
        )}
      </One>
    </>
  );
}
