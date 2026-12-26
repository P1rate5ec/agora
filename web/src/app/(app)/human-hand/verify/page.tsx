"use client";
import { PreviewTag } from "@/components/FeatureScreen";
import { VerifyPanel } from "@/components/humanhand/VerifyPanel";
import { PageHeader } from "@/components/ui";

export default function HumanHandVerifyPage() {
  return (
    <>
      <PageHeader title="Check a record" subtitle="Is this record unchanged since it was sealed?" actions={<PreviewTag />} back={{ href: "/human-hand", label: "Records" }} showTitleOnPhone />
      <VerifyPanel />
    </>
  );
}
