"use client";
import { Suspense } from "react";
import { PageHeader } from "@/components/ui";
import { Skeleton } from "@/components/kit";
import { PreviewTag } from "@/components/FeatureScreen";
import { NearMiss } from "@/components/nearmiss/NearMiss";

export default function NearMissPage() {
  return (
    <>
      <PageHeader title="Near-Miss Exchange" topBarTitle="Near-misses" subtitle="Share where an AI agent went wrong, as tests other teams can run." actions={<PreviewTag />} />
      <Suspense fallback={<Skeleton variant="card" count={3} />}>
        <NearMiss />
      </Suspense>
    </>
  );
}
