"use client";
import { useParams } from "next/navigation";
import { EngagementView } from "@/components/ftlabs/EngagementView";

export default function FineTuningProjectPage() {
  const { id } = useParams<{ id: string }>();
  return <EngagementView id={id} />;
}
