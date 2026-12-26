"use client";
import "@/styles/aitests.css";
import { useParams, useSearchParams } from "next/navigation";
import { ExamDetail } from "@/components/houseexam/ExamDetail";

export default function ExamPage() {
  const { id } = useParams<{ id: string }>();
  const run = useSearchParams()?.get("run") ?? null;
  return <ExamDetail key={`${id}:${run ?? ""}`} id={id} focusRun={run} />;
}
