"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { folklore } from "@/lib/api/folklore";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { Tabs, TabPanel } from "@/components/kit/Tabs";
import { BrowseEntries } from "@/components/folklore/BrowseEntries";
import { ReviewInbox } from "@/components/folklore/ReviewInbox";
import { MyStatements } from "@/components/folklore/MyStatements";

type Tab = "browse" | "review" | "mine";

function Folklore() {
  const asked = useSearchParams().get("tab");
  const [tab, setTab] = useState<Tab>(asked === "review" || asked === "mine" ? asked : "browse");
  // The server answers 404 while the feature's flag is off.
  const reviews = useApi(() => folklore.reviews().catch((e) => {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }), []);
  return (
    <>
      <PageHeader title="Folklore File" actions={<PreviewTag />} showSubtitleOnPhone
        subtitle="What insiders all know and nobody writes down: shown only after enough of them confirm it." />
      <p className="notice">These are shared impressions, not established facts. Report anything that is wrong or harmful.</p>
      {reviews.data === null ? <p className="card">This feature is not open on this server yet.</p> : (
        <>
          <Tabs base="folklore" label="Folklore File" value={tab} onChange={(t) => setTab(t as Tab)}
            items={[{ id: "browse", label: "Browse" }, { id: "review", label: "To check", count: reviews.data?.length }, { id: "mine", label: "Mine" }]} />
          <TabPanel base="folklore" id={tab}>
            {tab === "browse" && <BrowseEntries />}
            {tab === "review" && <ReviewInbox state={reviews} />}
            {tab === "mine" && <MyStatements />}
          </TabPanel>
        </>
      )}
    </>
  );
}

export default function FolklorePage() {
  return <Suspense><Folklore /></Suspense>;
}
