"use client";
import { useState } from "react";
import { PageHeader } from "@/components/ui";
import { Tabs, TabPanel } from "@/components/kit";
import { PreviewTag } from "@/components/FeatureScreen";
import { MyHandovers } from "./MyHandovers";
import { GroupDocuments } from "./GroupDocuments";
import { Projects } from "./Projects";
import { Offers } from "./Offers";

export const HANDOVER_TABS = [
  { id: "mine", label: "Handovers" }, { id: "documents", label: "Documents" },
  { id: "projects", label: "Projects" }, { id: "offers", label: "Offers" },
];

export function HandoverHome({ initial = "mine", group }: { initial?: string; group?: string }) {
  const [tab, setTab] = useState(HANDOVER_TABS.some((t) => t.id === initial) ? initial : "mine");
  return (
    <>
      <PageHeader title="Unfinished Business" topBarTitle="Handovers" subtitle="Hand work on properly, and find someone to finish what stalled, with credit agreed up front."
        actions={<div className="row"><PreviewTag /></div>} />
      <Tabs base="handover" label="Unfinished Business" items={HANDOVER_TABS} value={tab} onChange={setTab} />
      <TabPanel base="handover" id={tab}>
        {tab === "mine" && <MyHandovers />}
        {tab === "documents" && <GroupDocuments group={group} />}
        {tab === "projects" && <Projects group={group} />}
        {tab === "offers" && <Offers />}
      </TabPanel>
    </>
  );
}
