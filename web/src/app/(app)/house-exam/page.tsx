"use client";
import "@/styles/aitests.css";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { ExamList } from "@/components/houseexam/ExamList";

export default function HouseExamPage() {
  return (
    <>
      <PageHeader title="House Exam" subtitle="Test AI models on your own questions, not on someone else's benchmark." actions={<PreviewTag />} />
      <ExamList />
    </>
  );
}
