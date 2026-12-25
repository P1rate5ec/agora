"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { CheckForm } from "@/components/cleantitle/CheckForm";
import { History } from "@/components/cleantitle/Report";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit/Tabs";
import { PageHeader } from "@/components/ui";

function Screen() {
  const router = useRouter();
  const item = useSearchParams()?.get("item") ?? undefined;
  const [tab, setTab] = useState(item ? "check" : "history");
  return (
    <>
      <PageHeader title="Clean Title" subtitle="Before you use, buy or sell something: what was it built from, and do those terms allow your plan?" actions={<PreviewTag />} showSubtitleOnPhone />
      <Tabs base="ct" label="Clean Title" value={tab} onChange={setTab} items={[{ id: "history", label: "My checks" }, { id: "check", label: "New check" }]} />
      <TabPanel base="ct" id={tab}>
        {tab === "history" ? <History onNew={() => setTab("check")} /> : <CheckForm item={item} onDone={(r) => router.push(`/clean-title/${encodeURIComponent(r.report_id)}`)} />}
      </TabPanel>
    </>
  );
}
export default function CleanTitlePage() {
  return <Suspense><Screen /></Suspense>;
}
