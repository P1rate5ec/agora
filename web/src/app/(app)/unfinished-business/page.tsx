import { HandoverHome } from "@/components/handover/HandoverHome";

export default async function UnfinishedBusinessPage({ searchParams }: { searchParams: Promise<{ tab?: string }> }) {
  const { tab } = await searchParams;
  return <HandoverHome key={tab} initial={tab} />;
}
