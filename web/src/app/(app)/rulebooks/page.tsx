"use client";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { RulebooksScreen } from "@/components/collab/rulebooks/RulebooksScreen";

export default function RulebooksPage() {
  return (
    <>
      <PageHeader title="Rulebooks" subtitle="Your group agrees how shares are split on new things it makes." actions={<PreviewTag />} />
      <RulebooksScreen />
    </>
  );
}
