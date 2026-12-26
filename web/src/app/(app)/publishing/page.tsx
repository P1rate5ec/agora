"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { publishing } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { ErrorState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { ManuscriptList } from "@/components/publishing/ManuscriptList";
import { ReviewInbox } from "@/components/publishing/ReviewInbox";
import { JournalList } from "@/components/publishing/JournalList";
import { errorText, isMissing } from "@/components/publishing/parts";
import "@/styles/publishing.css";

function Publishing() {
  const router = useRouter();
  const asked = useSearchParams()?.get("tab") ?? "";
  // Journals are a separate switch on the server; it answers 404 while they are off.
  const journals = useApi(async () => {
    try { return await publishing.journals(); } catch (e) { if (isMissing(e)) return null; throw new Error(errorText(e)); }
  }, []);
  const reviews = useApi(() => publishing.invitations().then((r) => r.filter((i) => i.status === "invited").length).catch(() => 0), []);
  const on = journals.data !== null && (journals.data !== undefined || !!journals.error || asked === "journals");
  const tab = asked === "reviews" || (asked === "journals" && on) ? asked : "manuscripts";
  return (
    <>
      <PageHeader title="Publishing" subtitle="Write papers with your group, post them in public, and review each other's work." actions={<PreviewTag />} />
      <Tabs base="pub" label="Publishing" sticky value={tab} onChange={(t) => router.replace(t === "manuscripts" ? "/publishing" : `/publishing?tab=${t}`, { scroll: false })}
        items={[{ id: "manuscripts", label: "Manuscripts" }, { id: "reviews", label: "Reviews", count: reviews.data || undefined }, ...(on ? [{ id: "journals", label: "Journals" }] : [])]} />
      <TabPanel base="pub" id={tab}>
        {tab === "manuscripts" && <ManuscriptList />}
        {tab === "reviews" && <ReviewInbox />}
        {tab === "journals" && (journals.data ? <JournalList rows={journals.data} /> : journals.error ? <ErrorState message={journals.error} onRetry={journals.reload} /> : <Skeleton variant="card" count={2} label="Loading journals" />)}
      </TabPanel>
    </>
  );
}

export default function PublishingPage() {
  return <Suspense fallback={<Skeleton variant="card" count={2} label="Loading publishing" />}><Publishing /></Suspense>;
}
