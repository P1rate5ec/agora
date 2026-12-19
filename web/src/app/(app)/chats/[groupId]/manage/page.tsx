"use client";
import { Suspense } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { groups, type Group } from "@/lib/api/groups";
import { useQuery } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { GroupManage, type ManageSheet } from "@/components/groups/GroupManage";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import "@/styles/chats.css";

const SHEETS: ManageSheet[] = ["links", "invite", "requests", "members", "bans", "privacy", "ai", "recognition"];

/** /chats/<id>/manage: a group's admin tools (B4). `?open=links` (etc.) opens that tool's sheet at once. */
export default function ManageGroupPage() {
  return <Suspense fallback={<Skeleton variant="row" count={6} />}><Manage /></Suspense>;
}

function Manage() {
  const { groupId } = useParams<{ groupId: string }>();
  const openParam = useSearchParams()?.get("open") ?? null;
  const g = useQuery(["groups", groupId], () => groups.get(groupId));
  const members = useQuery(["groups", groupId, "members"], () => groups.members(groupId));
  const features = useFeatures().data;
  const agentsOn = isEnabled(features, "agents");
  const reputationOn = isEnabled(features, "reputation");
  const back = { href: `/chats/${encodeURIComponent(groupId)}`, label: g.data?.name ?? "Group" };
  const header = <PageHeader title="Manage group" subtitle={g.data?.name} back={back} />;
  if (g.error) return <>{header}<ErrorState message={`Could not open this group: ${g.error}`} onRetry={g.reload} /></>;
  if (g.loading || !g.data) return <>{header}<Skeleton variant="row" count={6} /></>;
  if (g.data.my_role !== "admin") {
    return (<>{header}<EmptyState glyph="private" title="Only group admins can manage this group"
      text="Ask an admin if something needs to change." actions={[{ label: "Back to the group", href: back.href }]} /></>);
  }
  const initial = SHEETS.includes(openParam as ManageSheet) ? (openParam as ManageSheet) : null;
  return (
    <>
      {header}
      <GroupManage group={g.data} members={members} agentsOn={agentsOn} reputationOn={reputationOn} initial={initial}
        onGroupChange={(patch: Partial<Group>) => g.setData({ ...g.data!, ...patch })} />
    </>
  );
}
