"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton, Tabs, TabPanel } from "@/components/kit";
import { Search } from "@/components/datafinder/Search";
import { MyRequests } from "@/components/datafinder/MyRequests";
import { MyGroup } from "@/components/datafinder/MyGroup";

const TABS = ["search", "requests", "group"] as const;

export default function WhoHasThisDataPage() {
  return <Suspense fallback={<Skeleton variant="row" count={3} />}><Screen /></Suspense>;
}

function Screen() {
  const router = useRouter();
  const params = useSearchParams();
  const tab = TABS.find((t) => t === params.get("tab")) ?? "search";
  const go = (t: string) => router.replace(`/who-has-this-data?tab=${t}`, { scroll: false });
  return (
    <>
      <PageHeader title="Who Has This Data" subtitle="Find data other groups hold. Names are shared only when both sides agree." actions={<PreviewTag />} />
      <Tabs base="df" label="Who Has This Data" sticky value={tab} onChange={go}
        items={[{ id: "search", label: "Search" }, { id: "requests", label: "My requests" }, { id: "group", label: "My group" }]} />
      <TabPanel base="df" id={tab}>
        {tab === "search" && <Search />}
        {tab === "requests" && <MyRequests onSearch={() => go("search")} />}
        {tab === "group" && <MyGroup initial={params.get("group") ?? ""} />}
      </TabPanel>
    </>
  );
}
