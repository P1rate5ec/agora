"use client";
import { useParams } from "next/navigation";
import { ReplicationDetail } from "@/components/missingpiece/ReplicationDetail";

export default function ReplicationPage() {
  const { id } = useParams<{ id: string }>();
  return <ReplicationDetail id={id} />;
}
