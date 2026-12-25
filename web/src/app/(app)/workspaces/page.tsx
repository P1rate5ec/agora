"use client";
import { Suspense } from "react";
import { WorkspacesScreen } from "@/components/collab/workspaces/WorkspacesScreen";

export default function WorkspacesPage() {
  return <Suspense><WorkspacesScreen /></Suspense>;
}
