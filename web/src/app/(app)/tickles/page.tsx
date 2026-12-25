"use client";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { TickleList } from "@/components/tickles/TickleList";

export default function TicklesPage() {
  return (
    <>
      <PageHeader title="Tickles" subtitle="Hypothetical questions, world-building and “is sci-fi becoming real?”. Your group votes proposals into the canon." actions={<PreviewTag />} />
      <TickleList />
    </>
  );
}
