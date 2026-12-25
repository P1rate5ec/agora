"use client";
import { useParams } from "next/navigation";
import { StoryView } from "@/components/makingof/StoryView";

export default function StoryPage() {
  const { id } = useParams<{ id: string }>();
  return <StoryView id={id} />;
}
