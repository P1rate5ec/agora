"use client";
import { useParams } from "next/navigation";
import { Editor } from "@/components/anomaly/Editor";

export default function EditAnomalyPage() {
  const { id } = useParams<{ id: string }>();
  return <Editor id={id} />;
}
