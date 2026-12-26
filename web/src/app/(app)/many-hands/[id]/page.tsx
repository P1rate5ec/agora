"use client";
import { useParams } from "next/navigation";
import { StudyPage } from "@/components/collab/many-hands/StudyPage";

export default function ManyHandsStudyPage() {
  const { id } = useParams<{ id: string }>();
  return <StudyPage id={id} />;
}
