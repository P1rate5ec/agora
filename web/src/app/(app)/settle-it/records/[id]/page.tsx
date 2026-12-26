"use client";
import { useParams } from "next/navigation";
import { PublicRecord } from "@/components/settleit/PublicRecord";

export default function RecordPage() {
  const { id } = useParams<{ id: string }>();
  return <PublicRecord id={id} />;
}
