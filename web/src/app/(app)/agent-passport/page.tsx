"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { AgentPassport } from "@/components/collab/agent-passport/AgentPassport";

/** `?tab=approvals` (or terms, check) opens that tab. */
function Page() {
  return <AgentPassport start={useSearchParams()?.get("tab")} />;
}

export default function AgentPassportPage() {
  return <Suspense><Page /></Suspense>;
}
