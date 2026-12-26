"use client";
import { Suspense } from "react";
import { PageHeader } from "@/components/ui";
import { Skeleton } from "@/components/kit";
import { PreviewTag } from "@/components/FeatureScreen";
import { RaceRadar } from "@/components/raceradar/RaceRadar";

export default function RaceRadarPage() {
  return (
    <>
      <PageHeader title="Race Radar" subtitle="Hear early when someone is close to your work, without showing it." actions={<PreviewTag />} />
      <Suspense fallback={<Skeleton variant="card" count={3} />}>
        <RaceRadar />
      </Suspense>
    </>
  );
}
