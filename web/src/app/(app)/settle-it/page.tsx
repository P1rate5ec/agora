"use client";
import "@/styles/settle.css";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { SettleList } from "@/components/settleit/SettleList";

export default function SettleItPage() {
  return (
    <div className="fx">
      <PageHeader title="Settle It" subtitle="Turn a disagreement into a test you both agree on before seeing the result." actions={<PreviewTag />} />
      <SettleList />
    </div>
  );
}
