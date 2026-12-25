"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { NeutralGround } from "@/components/collab/neutral-ground/NeutralGround";

function FromQuery() {
  return <NeutralGround roomId={useSearchParams().get("room")} />;
}

export default function NeutralGroundPage() {
  return <Suspense><FromQuery /></Suspense>;
}
