"use client";
import { useParams } from "next/navigation";
import { RequestDetail } from "@/components/missingpiece/RequestDetail";

export default function MissingPieceDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <RequestDetail id={id} />;
}
