"use client";
import { useParams } from "next/navigation";
import { IdeaView } from "@/components/ideamarket/IdeaView";

export default function IdeaDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <IdeaView id={id} />;
}
