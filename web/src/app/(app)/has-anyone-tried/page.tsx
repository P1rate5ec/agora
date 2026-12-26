"use client";
import { Suspense } from "react";
import { PageHeader } from "@/components/ui";
import { Page, Skeleton } from "@/components/kit";
import { PreviewTag } from "@/components/FeatureScreen";
import { HasAnyoneTried } from "@/components/collab/has-anyone-tried/HasAnyoneTried";

export default function HasAnyoneTriedPage() {
  return (
    <Page width="form">
      <PageHeader title="Has Anyone Tried This?" topBarTitle="Tried this?" subtitle="Ask research groups quietly. You get totals, never names." actions={<PreviewTag />} />
      <Suspense fallback={<Skeleton variant="card" count={2} />}><HasAnyoneTried /></Suspense>
    </Page>
  );
}
