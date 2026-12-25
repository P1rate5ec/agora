"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { AssistsScreen } from "@/components/collab/assists/AssistsScreen";

function FromQuery() {
  return <AssistsScreen to={useSearchParams().get("to")} />;
}

export default function AssistsPage() {
  return <Suspense><FromQuery /></Suspense>;
}
