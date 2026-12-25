"use client";
import { useParams } from "next/navigation";
import { traveling } from "@/lib/api/traveling";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { PackageDetail } from "@/components/traveling/PackageDetail";

export default function TravelingDetailPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => traveling.get(id), [id]);
  return (
    <>
      <PageHeader title={s.data?.title ?? "Traveling Analysis"} topBarTitle="Traveling Analysis" showTitleOnPhone back={{ href: "/traveling-analysis", label: "Traveling Analysis" }} actions={<PreviewTag />} />
      <Async state={s}>{(p) => <PackageDetail p={p} onChange={s.setData} />}</Async>
    </>
  );
}
