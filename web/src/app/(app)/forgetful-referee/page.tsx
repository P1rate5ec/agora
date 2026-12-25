"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { referee } from "@/lib/api/referee";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton, TabPanel, Tabs } from "@/components/kit";
import { WhereItRuns } from "@/components/trustchecks/parts";
import { useLinkedParty } from "@/components/trustchecks/PartyPicker";
import { RefereeList } from "@/components/referee/RefereeList";
import { RefereeNew } from "@/components/referee/RefereeNew";

export default function RefereePage() {
  return <Suspense fallback={<Skeleton variant="card" count={2} />}><Referee /></Suspense>;
}

function Referee() {
  const linked = useLinkedParty(useSearchParams().get("with"));
  const [tab, setTab] = useState(linked ? "new" : "mine");
  const info = useApi(() => referee.info(), []);
  return (
    <>
      <PageHeader showSubtitleOnPhone title="Forgetful Referee" subtitle="Find out whether two secrets overlap without showing them to each other. A referee reads both, answers a few yes or no questions you both agreed on, then forgets everything." actions={<PreviewTag />} />
      <Tabs base="referee" label="Forgetful Referee" value={tab} onChange={setTab} sticky items={[{ id: "mine", label: "Your checks" }, { id: "new", label: "New check" }]} />
      <div className="stack" style={{ marginTop: 16 }}>
        <Async state={info}>{(i) => <WhereItRuns info={i} standIn={i.where === "demo"} />}</Async>
        <TabPanel base="referee" id={tab}>
          {tab === "mine" ? <RefereeList onNew={() => setTab("new")} />
            : <Async state={info} skeleton="field">{(i) => (i.available ? <RefereeNew info={i} linked={linked} /> : <p className="muted">New checks cannot start here yet.</p>)}</Async>}
        </TabPanel>
      </div>
    </>
  );
}
