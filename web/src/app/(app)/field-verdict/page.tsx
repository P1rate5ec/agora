"use client";
import "@/styles/aitests.css";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { FieldVerdict } from "@/components/fieldverdict/FieldVerdict";

export default function FieldVerdictPage() {
  const tab = useSearchParams()?.get("tab") ?? null;
  return (
    <>
      <PageHeader title="Field Verdict" subtitle="Practitioners judge AI answers without knowing which model wrote them." showSubtitleOnPhone actions={<PreviewTag />} />
      <FieldVerdict key={tab} start={tab} />
    </>
  );
}
