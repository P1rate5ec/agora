"use client";
import { useParams } from "next/navigation";
import { MatchView } from "@/components/anomaly/MatchView";

export default function AnomalyMatchPage() {
  const { id } = useParams<{ id: string }>();
  return <MatchView id={id} />;
}
