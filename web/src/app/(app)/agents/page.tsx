import { Suspense } from "react";
import { PageHeader } from "@/components/ui";
import { MyAi } from "@/components/agents/MyAi";

export default function MyAiPage() {
  return (
    <>
      <PageHeader title="My AI" subtitle="Your own assistant. It is off until you turn it on, and it is always labelled as AI." />
      <Suspense><MyAi /></Suspense>
    </>
  );
}
