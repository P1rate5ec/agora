"use client";
import { useParams } from "next/navigation";
import { TickleDetail } from "@/components/tickles/TickleDetail";

export default function TickleDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <TickleDetail id={id} />;
}
