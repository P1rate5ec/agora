"use client";
import { useParams } from "next/navigation";
import { SkillDetail } from "@/components/skills/SkillDetail";

export default function SkillPage() {
  const { id } = useParams<{ id: string }>();
  return <SkillDetail key={id} id={decodeURIComponent(id)} />;
}
