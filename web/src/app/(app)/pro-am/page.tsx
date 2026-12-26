"use client";
import { Suspense } from "react";
import { ProAmScreen } from "@/components/collab/pro-am/ProAmScreen";

export default function ProAmPage() {
  return <Suspense fallback={null}><ProAmScreen /></Suspense>;
}
