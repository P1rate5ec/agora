"use client";
import { featureBySlug } from "@/lib/features";
import { FeatureScreen } from "@/components/FeatureScreen";
import { WhenEnabled } from "@/components/WhenEnabled";
import { OverMyShoulder } from "@/components/oms/OverMyShoulder";

export default function OverMyShoulderPage() {
  return (
    <>
      <FeatureScreen feature={featureBySlug("over-my-shoulder")!} />
      <WhenEnabled module="overmyshoulder"><OverMyShoulder /></WhenEnabled>
    </>
  );
}
