"use client";
import { useParams } from "next/navigation";
import { Detail } from "@/components/secondopinion/Detail";

export default function SecondOpinionDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <Detail id={id} />;
}
