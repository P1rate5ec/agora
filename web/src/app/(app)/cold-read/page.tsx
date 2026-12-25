"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { MineTab } from "@/components/coldread/MineTab";
import { ReadTab } from "@/components/coldread/ReadTab";
import { SubmissionScreen } from "@/components/coldread/SubmissionScreen";
import { PreviewTag } from "@/components/FeatureScreen";
import { RouteSkeleton, TabPanel, Tabs } from "@/components/kit";
import { PageHeader } from "@/components/ui";

/** /cold-read?tab=read|mine ; /cold-read?abstract=<id> : one of my abstracts with its readings. */
export default function ColdReadPage() {
  return <Suspense fallback={<RouteSkeleton />}><ColdRead /></Suspense>;
}

function ColdRead() {
  const params = useSearchParams();
  const router = useRouter();
  const abstract = params.get("abstract");
  if (abstract) return <SubmissionScreen key={abstract} id={abstract} />;
  const tab = params.get("tab") === "mine" ? "mine" : "read";
  return (
    <>
      <PageHeader title="Cold Read" subtitle="A stranger reads your abstract for 60 seconds, then writes what they understood." actions={<PreviewTag />} />
      <Tabs base="cr" label="Cold Read" value={tab} onChange={(t) => router.replace(t === "mine" ? "/cold-read?tab=mine" : "/cold-read")}
        items={[{ id: "read", label: "Read" }, { id: "mine", label: "My abstracts" }]} />
      <TabPanel base="cr" id={tab}>{tab === "mine" ? <MineTab /> : <ReadTab />}</TabPanel>
    </>
  );
}
