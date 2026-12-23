"use client";
import { PageHeader } from "@/components/ui";
import { FeatureQueues } from "@/components/staff/FeatureQueues";

/** /feature-queues: staff work of the features that are switched on. */
export default function FeatureQueuesPage() {
  return (
    <>
      <PageHeader title="Feature queues" subtitle="What each switched-on feature needs from staff. Every action is logged." />
      <FeatureQueues />
    </>
  );
}
