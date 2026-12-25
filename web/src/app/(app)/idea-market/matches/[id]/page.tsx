"use client";
import { useParams } from "next/navigation";
import { MatchView } from "@/components/ideamarket/MatchView";

export default function MatchPage() {
  const { id } = useParams<{ id: string }>();
  return <MatchView id={id} />;
}
