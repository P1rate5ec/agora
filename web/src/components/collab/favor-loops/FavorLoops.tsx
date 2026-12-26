"use client";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, PageHeader } from "@/components/ui";
import { EmptyState, TabPanel, Tabs } from "@/components/kit";
import { useApi } from "@/lib/useApi";
import { favorApi, ITEM_PAGE, LOOP_PAGE, type Loop } from "./api";
import { Listings } from "./Listings";
import { LoopCard } from "./LoopCard";

const OPEN = new Set(["proposed", "active"]);

export function FavorLoops() {
  const linked = useSearchParams()?.get("loop") ?? "";
  const [tab, setTab] = useState("loops");
  const [itemLimit, setItemLimit] = useState(ITEM_PAGE);
  const [loopLimit, setLoopLimit] = useState(LOOP_PAGE);
  const items = useApi(() => favorApi.items(itemLimit), [itemLimit]);
  const loops = useApi(() => favorApi.loops(loopLimit), [loopLimit]);

  // A loop answered, confirmed or left changes what the listings show.
  const changed = (next: Loop) => {
    loops.setData((all) => (all ?? []).map((l) => (l.id === next.id ? next : l)));
    items.reload();
  };
  const ready = !!loops.data;
  useEffect(() => {
    if (ready && linked) document.getElementById(`card-${linked}`)?.scrollIntoView?.({ block: "start" });
  }, [ready, linked]);
  const waiting = loops.data?.filter((l) => l.status === "proposed" && !l.my_answer).length ?? 0;

  return (
    <>
      <PageHeader title="Favor Loops" subtitle="Trade small favours in a circle. No money, no points." actions={<PreviewTag />} />
      <Tabs base="fl" label="Favor Loops" sticky value={tab} onChange={setTab}
        items={[{ id: "loops", label: "My loops", count: waiting || undefined }, { id: "items", label: "My offers and needs" }]} />
      <TabPanel base="fl" id={tab} className="stack">
        {tab === "items" ? (
          <Listings state={items} more={(items.data?.length ?? 0) >= itemLimit} onMore={() => setItemLimit((n) => n + ITEM_PAGE)}
            onShowLoops={() => setTab("loops")} />
        ) : (
          <>
            <p className="notice flush">Each night Agora looks for circles of two to four people: you help one person, someone else helps you. Nothing starts until everyone accepts. Check your institution’s rules before offering instrument time.</p>
            <Async state={loops} empty={(d) => d.length === 0} emptyState={
              <EmptyState glyph="quiet" title="No loop yet" text="List something you can offer and something you need. You are told when a loop is found."
                actions={[{ label: "My offers and needs", onClick: () => setTab("items") }]} />
            }>
              {(all) => (
                <>
                  {[...all].sort((a, b) => Number(OPEN.has(b.status)) - Number(OPEN.has(a.status))).map((l) => (
                    <LoopCard key={l.id} loop={l} focused={l.id === linked} onChange={changed} />
                  ))}
                  {all.length >= loopLimit && <button type="button" className="btn" onClick={() => setLoopLimit((n) => n + LOOP_PAGE)}>Show older loops</button>}
                </>
              )}
            </Async>
          </>
        )}
      </TabPanel>
    </>
  );
}
