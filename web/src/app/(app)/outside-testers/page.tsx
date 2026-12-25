"use client";
import Link from "next/link";
import { useState } from "react";
import { featureBySlug } from "@/lib/features";
import { PageHeader } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { Page, Tabs, TabPanel } from "@/components/kit";
import { MyProgrammes, OpenProgrammes } from "@/components/outsidetesters/ProgrammeLists";

export default function OutsideTestersPage() {
  const [tab, setTab] = useState("mine");
  return (
    <Page width="form">
      <PageHeader title="Outside Testers" subtitle="Independent specialists test the AI system of a group, under rules both sides agree to."
        actions={<><PreviewTag /><Link className="btn btn-primary" href="/outside-testers/new">New programme</Link></>} />
      <Notices items={featureBySlug("outside-testers")?.notices} />
      <Tabs label="Outside Testers" base="oth" value={tab} onChange={setTab} items={[{ id: "mine", label: "Mine" }, { id: "open", label: "Open programmes" }]} />
      <TabPanel base="oth" id={tab}>{tab === "mine" ? <MyProgrammes onBrowse={() => setTab("open")} /> : <OpenProgrammes />}</TabPanel>
    </Page>
  );
}
