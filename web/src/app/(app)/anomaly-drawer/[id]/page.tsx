"use client";
import { useParams } from "next/navigation";
import { EntryView } from "@/components/anomaly/EntryView";

export default function AnomalyEntryPage() {
  const { id } = useParams<{ id: string }>();
  return <EntryView id={id} />;
}
