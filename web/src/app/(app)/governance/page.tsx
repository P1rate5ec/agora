"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { Governance } from "@/components/governance/Governance";

/** `?group=` opens that group (from its page or an alert), `?tab=disputes` the disputes. */
function FromAddress() {
  const asked = useSearchParams();
  const group = asked?.get("group") ?? "";
  return <Governance key={group} group={group} disputes={asked?.get("tab") === "disputes"} />;
}

export default function GovernancePage() {
  return (
    <>
      <PageHeader title="Governance" subtitle="How your group decides: votes, rules and disputes." />
      <Suspense><FromAddress /></Suspense>
    </>
  );
}
