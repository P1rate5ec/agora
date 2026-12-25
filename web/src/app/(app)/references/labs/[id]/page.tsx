"use client";
import { useParams } from "next/navigation";
import { LabPage } from "@/components/labrefs/LabPage";

export default function ReferenceLabPage() {
  const { id } = useParams<{ id: string }>();
  return <LabPage id={id} />;
}
