"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CoopModel, coopHref } from "@/components/collab/co-op-model/CoopModel";

function FromQuery() {
  const router = useRouter();
  const query = useSearchParams();
  return <CoopModel coopId={query.get("coop")} tab={query.get("tab")} onOpen={(id) => router.push(coopHref(id))} />;
}

export default function CoopModelPage() {
  return <Suspense><FromQuery /></Suspense>;
}
