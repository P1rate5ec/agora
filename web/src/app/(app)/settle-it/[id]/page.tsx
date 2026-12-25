"use client";
import { useParams } from "next/navigation";
import { SettleDetail } from "@/components/settleit/SettleDetail";

export default function DisputePage() {
  const { id } = useParams<{ id: string }>();
  return <SettleDetail id={id} />;
}
