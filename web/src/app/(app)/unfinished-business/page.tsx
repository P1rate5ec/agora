import { HandoverHome } from "@/components/handover/HandoverHome";

export default async function UnfinishedBusinessPage({ searchParams }: { searchParams: Promise<{ tab?: string; group?: string }> }) {
  const { tab, group } = await searchParams;
  return <HandoverHome key={`${tab}:${group}`} initial={tab} group={group} />;
}
