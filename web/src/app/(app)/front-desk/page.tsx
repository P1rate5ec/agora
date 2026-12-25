"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AskedList } from "@/components/frontdesk/AskedList";
import { DeskList } from "@/components/frontdesk/DeskList";
import { DeskScreen } from "@/components/frontdesk/DeskScreen";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { RouteSkeleton } from "@/components/kit";
import { PageHeader } from "@/components/ui";

/** /front-desk?tab=desks|asked ; /front-desk?desk=<id>&view=questions|notes|settings|numbers&q=<question> : one desk. */
export default function FrontDeskPage() {
  return <Suspense fallback={<RouteSkeleton />}><FrontDesk /></Suspense>;
}

function FrontDesk() {
  const params = useSearchParams();
  const router = useRouter();
  const desk = params.get("desk");
  if (desk) return <DeskScreen key={desk} id={desk} />;
  const tab = params.get("tab") === "asked" ? "asked" : "desks";
  return (
    <>
      <PageHeader title="Front Desk" subtitle="A public page for your paper. Readers ask what the paper left out; you answer once, for everyone." actions={<PreviewTag />} />
      <Tabs base="fd" label="Front Desk" value={tab} onChange={(t) => router.replace(t === "asked" ? "/front-desk?tab=asked" : "/front-desk")}
        items={[{ id: "desks", label: "My desks" }, { id: "asked", label: "I asked" }]} />
      <TabPanel base="fd" id={tab}>{tab === "asked" ? <AskedList /> : <DeskList />}</TabPanel>
    </>
  );
}
