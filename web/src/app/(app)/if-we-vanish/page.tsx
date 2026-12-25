"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { IfWeVanishScreen } from "@/components/collab/if-we-vanish/Screen";

function FromAddress() {
  return <IfWeVanishScreen depositId={useSearchParams().get("deposit")} />;
}

export default function IfWeVanishPage() {
  return <Suspense><FromAddress /></Suspense>;
}
