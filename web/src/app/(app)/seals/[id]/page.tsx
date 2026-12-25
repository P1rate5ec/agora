"use client";
import { useParams } from "next/navigation";
import { Async, PageHeader } from "@/components/ui";
import { SealDetail } from "@/components/seals/SealDetail";
import { seals } from "@/lib/api/seals";
import { useApi } from "@/lib/useApi";

export default function SealPage() {
  const { id } = useParams<{ id: string }>();
  const state = useApi(() => seals.get(id), [id]);
  return (
    <>
      <PageHeader title={state.data?.title || "Seal"} back={{ href: "/seals", label: "Seals" }} />
      <Async state={state}>{(x) => <SealDetail x={x} onChange={state.setData} />}</Async>
    </>
  );
}
