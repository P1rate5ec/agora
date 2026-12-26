"use client";
import { Suspense } from "react";
import { useRouter } from "next/navigation";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { PagedList, useTab } from "@/components/missingpiece/common";
import { NewReplication, ReplicationCard } from "@/components/missingpiece/Replications";
import { replications } from "@/lib/api/missingpiece";

const TABS = ["open", "mine", "new"] as const;

export default function ReplicatePage() {
  return <Suspense fallback={<Skeleton variant="card" count={3} />}><Screen /></Suspense>;
}

function Screen() {
  const router = useRouter();
  const [tab, setTab] = useTab(TABS, "open");
  const ask = [{ label: "Ask for a replication", onClick: () => setTab("new") }];
  return (
    <div className="mp">
      <PageHeader title="Replicate This" subtitle="Ask others to repeat a finding, or repeat one and report what came out." actions={<PreviewTag />} />
      <Tabs base="rp" sticky label="Replicate This" value={tab} onChange={setTab}
        items={[{ id: "open", label: "Open" }, { id: "mine", label: "Yours" }, { id: "new", label: "New challenge" }]} />
      <TabPanel base="rp" id={tab}>
        {tab === "open" && <PagedList key="open" label="Open challenges" load={replications.list} keyOf={(c) => c.id}
          empty={<EmptyState glyph="again" title="No open challenges" text="Have a finding that others should repeat? Post it here." actions={ask} />}>{(c) => <ReplicationCard c={c} />}</PagedList>}
        {tab === "mine" && <PagedList key="mine" label="Your challenges and reports" load={replications.mine} keyOf={(c) => c.id}
          empty={<EmptyState glyph="again" title="Nothing here yet" text="Challenges you post and the ones you report on stay here." actions={ask} />}>{(c) => <ReplicationCard c={c} />}</PagedList>}
        {tab === "new" && <NewReplication onDone={(id) => router.push(`/replicate/${encodeURIComponent(id)}`)} />}
      </TabPanel>
    </div>
  );
}
