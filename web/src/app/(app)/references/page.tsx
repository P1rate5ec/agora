"use client";
import { Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { account } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { AskedTab, MyLabs } from "@/components/labrefs/AskedTab";
import { AskTab } from "@/components/labrefs/Labs";

const TABS = [{ id: "ask", label: "Ask" }, { id: "asked", label: "For you" }, { id: "labs", label: "My labs" }];

function References() {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab = TABS.find((t) => t.id === asked)?.id ?? "ask";
  const me = useApi(() => account.me(), []);
  const staff = me.data?.roles.some((r) => r === "moderator" || r === "admin") ?? false;
  return (
    <>
      <PageHeader title="Two-Way References" topBarTitle="References" subtitle="Before you join a lab, privately ask people who worked there." actions={<>{staff && <Link className="btn btn-sm" href="/references/reports">Reports</Link>}<PreviewTag /></>} />
      <Tabs base="lr" label="References" items={TABS} value={tab} onChange={(id) => router.replace(id === "ask" ? "/references" : `/references?tab=${id}`, { scroll: false })} sticky />
      <TabPanel base="lr" id={tab} className="pr-narrow">{tab === "ask" ? <AskTab /> : tab === "asked" ? <AskedTab /> : <MyLabs />}</TabPanel>
    </>
  );
}

export default function ReferencesPage() {
  return <Suspense><References /></Suspense>;
}
