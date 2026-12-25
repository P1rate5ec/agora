"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { RulebooksScreen } from "@/components/collab/rulebooks/RulebooksScreen";

/** `?group=` opens that group's rulebook. */
function FromAddress() {
  const group = useSearchParams()?.get("group") ?? "";
  return <RulebooksScreen key={group} group={group} />;
}

export default function RulebooksPage() {
  return (
    <>
      <PageHeader title="Rulebooks" subtitle="Your group agrees how shares are split on new things it makes." actions={<PreviewTag />} />
      <Suspense><FromAddress /></Suspense>
    </>
  );
}
