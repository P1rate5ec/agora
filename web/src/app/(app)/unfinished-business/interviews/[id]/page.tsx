"use client";
import { useParams } from "next/navigation";
import { HandoverPage } from "@/components/handover/HandoverPage";

export default function HandoverDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <HandoverPage id={id} />;
}
