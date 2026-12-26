"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { Skeleton } from "@/components/kit";
import { Drawer } from "@/components/anomaly/Drawer";

function Inner() {
  return <Drawer tab={useSearchParams().get("tab") === "matches" ? "matches" : "drawer"} />;
}

/** /anomaly-drawer (my results) and /anomaly-drawer?tab=matches. */
export default function AnomalyDrawerPage() {
  return <Suspense fallback={<Skeleton variant="row" count={3} />}><Inner /></Suspense>;
}
