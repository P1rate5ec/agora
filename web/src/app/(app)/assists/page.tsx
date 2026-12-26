"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { AssistsScreen } from "@/components/collab/assists/AssistsScreen";

function FromQuery() {
  const params = useSearchParams();
  const tab = params.get("tab");
  // Keyed: opening a notification while already here still moves to its tab.
  return <AssistsScreen key={tab ?? ""} to={params.get("to")} start={tab === "received" || tab === "given" ? tab : null} />;
}

export default function AssistsPage() {
  return <Suspense><FromQuery /></Suspense>;
}
