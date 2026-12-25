"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { score } from "@/lib/api/score";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton, TabPanel, Tabs } from "@/components/kit";
import { WhereItRuns } from "@/components/trustchecks/parts";
import { useLinkedParty } from "@/components/trustchecks/PartyPicker";
import { ScoreList } from "@/components/score/ScoreList";
import { ScoreNew } from "@/components/score/ScoreNew";

export default function ScorePage() {
  return <Suspense fallback={<Skeleton variant="card" count={2} />}><Score /></Suspense>;
}

function Score() {
  const linked = useLinkedParty(useSearchParams().get("with"));
  const [tab, setTab] = useState(linked ? "new" : "mine");
  const info = useApi(() => score.info(), []);
  return (
    <>
      <PageHeader showSubtitleOnPhone title="Score" subtitle="Test one group's model on another group's data. Neither sees the other's files. Only the numbers you agreed on come out, signed by both." actions={<PreviewTag />} />
      <Tabs base="score" label="Score" value={tab} onChange={setTab} sticky items={[{ id: "mine", label: "Your scores" }, { id: "new", label: "New score" }]} />
      <div className="stack" style={{ marginTop: 16 }}>
        <Async state={info}>{(i) => <WhereItRuns info={i} standIn={i.stand_in} />}</Async>
        <TabPanel base="score" id={tab}>
          {tab === "mine" ? <ScoreList onNew={() => setTab("new")} />
            : <Async state={info} skeleton="field">{(i) => (i.available ? <ScoreNew info={i} linked={linked} /> : <p className="muted">New scores cannot start here yet.</p>)}</Async>}
        </TabPanel>
      </div>
    </>
  );
}
