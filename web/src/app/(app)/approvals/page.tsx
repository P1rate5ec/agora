import { PageHeader } from "@/components/ui";
import { Approvals } from "@/components/approvals/Approvals";

export default function ApprovalsPage() {
  return (
    <>
      <PageHeader title="AI drafts" subtitle="What your AI wrote and wants to do for you. Nothing happens until you approve it." />
      <Approvals />
    </>
  );
}
