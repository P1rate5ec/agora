"use client";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Chips, EmptyState, Select, SectionHeading, TabPanel, Tabs } from "@/components/kit";
import { Async } from "@/components/ui";
import { lookThenPay, type Listing, type Page, type Purchase } from "@/lib/api/lookthenpay";
import { useApi, type ApiState } from "@/lib/useApi";
import { Problem, useAction } from "@/components/deals/parts";
import { ListingCard, PurchaseCard } from "./ListingCards";
import { KIND_WORDS, yourTurn } from "./words";

const TABS = ["browse", "buying", "selling"] as const;

/** Adds the next page to what is on screen. */
export function MoreButton<T>({ state, load }: { state: ApiState<Page<T>>; load: (cursor: number) => Promise<Page<T>> }) {
  const a = useAction();
  const next = state.data?.next_cursor;
  if (!next) return null;
  return (
    <div className="stack" style={{ marginTop: 12 }}>
      <Problem error={a.error} />
      <div><button type="button" className="btn" disabled={a.busy} onClick={() => void a.run(async () => {
        const page = await load(next);
        state.setData((cur) => ({ items: [...(cur?.items ?? []), ...page.items], next_cursor: page.next_cursor }));
      })}>{a.busy ? "Loading…" : "Show more"}</button></div>
    </div>
  );
}

function Browse() {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("new");
  useEffect(() => { const t = setTimeout(() => setQ(typed.trim()), 300); return () => clearTimeout(t); }, [typed]);
  const load = (cursor?: number) => lookThenPay.listings({ q, kind, sort, cursor });
  const state = useApi(() => load(), [q, kind, sort]);
  return (
    <div className="stack">
      <div className="field">
        <label htmlFor="ltp-q">Search listings</label>
        <input id="ltp-q" type="search" maxLength={200} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Species counts, sea levels…" />
      </div>
      <div className="deal-filters">
        <Chips label="Kind" value={kind} onChange={setKind} items={[{ id: "", label: "All" }, ...Object.entries(KIND_WORDS).map(([id, label]) => ({ id, label }))]} />
        <Select aria-label="Sort" look="chip" value={sort} onChange={setSort} options={[{ value: "new", label: "Newest" }, { value: "price_low", label: "Lowest price" }, { value: "price_high", label: "Highest price" }]} />
      </div>
      <Async state={state} empty={(d) => d.items.length === 0} emptyState={q || kind
        ? <EmptyState glyph="search" title="Nothing matches" text="Try other words or another kind." actions={[{ label: "Clear the filters", onClick: () => { setTyped(""); setQ(""); setKind(""); } }]} />
        : <EmptyState glyph="view" title="No listings yet" text="Have data others could use? List it, and set what a buyer can check." actions={[{ label: "List a file", href: "/look-then-pay/new" }]} />}>
        {(d) => <ul className="deal-list" aria-label="Listings">{d.items.map((l: Listing) => <li key={l.id}><ListingCard l={l} own={l.mine} /></li>)}</ul>}
      </Async>
      <MoreButton state={state} load={load} />
    </div>
  );
}

function PurchaseList({ role, empty }: { role: "buyer" | "seller"; empty: React.ReactNode }) {
  const load = (cursor?: number) => lookThenPay.purchases({ role, cursor });
  const state = useApi(() => load(), [role]);
  return (
    <>
      <Async state={state} empty={(d) => d.items.length === 0} emptyState={empty}>
        {(d) => {
          const rows = [...d.items].sort((a: Purchase, b: Purchase) => Number(yourTurn(b)) - Number(yourTurn(a)));
          return <ul className="deal-list" aria-label={role === "buyer" ? "What I am buying" : "Sales"}>{rows.map((p) => <li key={p.id}><PurchaseCard p={p} /></li>)}</ul>;
        }}
      </Async>
      <MoreButton state={state} load={load} />
    </>
  );
}

function Selling() {
  const load = (cursor?: number) => lookThenPay.listings({ mine: true, cursor });
  const state = useApi(() => load(), []);
  return (
    <div className="stack">
      <SectionHeading action={<Link className="btn btn-sm" href="/look-then-pay/new">List a file</Link>}>My listings</SectionHeading>
      <Async state={state} empty={(d) => d.items.length === 0}
        emptyState={<EmptyState compact glyph="publish" title="You have not listed anything" text="Your file stays on your device until someone wants to buy it." />}>
        {(d) => <ul className="deal-list" aria-label="My listings">{d.items.map((l) => <li key={l.id}><ListingCard l={l} own /></li>)}</ul>}
      </Async>
      <MoreButton state={state} load={load} />
      <SectionHeading>Sales</SectionHeading>
      <PurchaseList role="seller" empty={<EmptyState compact glyph="wait" title="No sales yet" text="You get a notification when someone wants to buy one of your files." />} />
    </div>
  );
}

export function Market() {
  const router = useRouter();
  const asked = useSearchParams().get("tab") ?? "";
  const tab = (TABS as readonly string[]).includes(asked) ? asked : "browse";
  return (
    <>
      <Tabs base="ltp" label="Look Then Pay" sticky value={tab} onChange={(t) => router.replace(t === "browse" ? "/look-then-pay" : `/look-then-pay?tab=${t}`)}
        items={[{ id: "browse", label: "Browse" }, { id: "buying", label: "Buying" }, { id: "selling", label: "Selling" }]} />
      <TabPanel base="ltp" id={tab}>
        {tab === "browse" ? <Browse /> : tab === "selling" ? <Selling />
          : <PurchaseList role="buyer" empty={<EmptyState glyph="view" title="You are not buying anything" text="Find a file, see what it claims, and pay only after the file is here and every claim can be checked." actions={[{ label: "Browse listings", href: "/look-then-pay" }]} />} />}
      </TabPanel>
    </>
  );
}
