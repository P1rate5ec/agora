"use client";
import { useParams } from "next/navigation";
import { VerifyAssist } from "@/components/collab/assists/VerifyAssist";

export default function CheckAssistPage() {
  const { id } = useParams<{ id: string }>();
  return <VerifyAssist id={id} />;
}
