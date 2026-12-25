import { PageHeader } from "@/components/ui";
import { PickGroup } from "@/components/agents/PickGroup";

export default function GroupAssistantPage() {
  return (
    <>
      <PageHeader title="Group AI assistant" subtitle="Ask a group's assistant. Answers are always labelled AI." />
      <PickGroup />
    </>
  );
}
