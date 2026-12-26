"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { traveling } from "@/lib/api/traveling";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton, TabPanel, Tabs } from "@/components/kit";
import { WhereItRuns } from "@/components/trustchecks/parts";
import { Datasets } from "@/components/traveling/Datasets";
import { NewRequest } from "@/components/traveling/NewRequest";
import { PackageList } from "@/components/traveling/PackageList";

export default function TravelingPage() {
  return <Suspense fallback={<Skeleton variant="card" count={2} />}><Traveling /></Suspense>;
}

function Traveling() {
  const linked = /^group:([A-Za-z0-9_-]{1,64})$/.exec(useSearchParams().get("with") ?? "")?.[1] ?? null;
  const [tab, setTab] = useState(linked ? "new" : "mine");
  const info = useApi(() => traveling.info(), []);
  return (
    <>
      <PageHeader showSubtitleOnPhone title="Traveling Analysis" subtitle="Instead of asking for somebody's data, send your code to it. The data's group reads the code, runs it on their side, and only a small table they release comes back." actions={<PreviewTag />} />
      <Tabs base="traveling" label="Traveling Analysis" value={tab} onChange={setTab} sticky items={[{ id: "mine", label: "Requests" }, { id: "new", label: "Send code" }, { id: "data", label: "Our data" }]} />
      <div className="stack" style={{ marginTop: 16 }}>
        <Async state={info}>{(i) => <WhereItRuns info={i} standIn={i.stand_in} />}</Async>
        <TabPanel base="traveling" id={tab}>
          {tab === "mine" ? <PackageList onNew={() => setTab("new")} />
            : <Async state={info} skeleton="field">{(i) => tab === "data" ? <Datasets info={i} />
              : i.available ? <NewRequest info={i} linkedGroup={linked} /> : <p className="muted">Nothing can be sent here yet.</p>}</Async>}
        </TabPanel>
      </div>
    </>
  );
}
