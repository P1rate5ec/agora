"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CoopModel, coopHref } from "@/components/collab/co-op-model/CoopModel";

function FromQuery() {
  const router = useRouter();
  return <CoopModel coopId={useSearchParams().get("coop")} onOpen={(id) => router.push(coopHref(id))} />;
}

export default function CoopModelPage() {
  return <Suspense><FromQuery /></Suspense>;
}
