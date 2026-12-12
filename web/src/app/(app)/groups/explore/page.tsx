"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { Skeleton } from "@/components/kit";
import { GroupDirectory } from "@/components/groups/GroupDirectory";

/** /groups/explore?q= : the public group directory (plan Phase 2 item 6). */
export default function ExploreGroupsPage() {
  return (
    <>
      <PageHeader title="Find a group" topBarTitle="Find a group" subtitle="Public groups you can ask to join."
        back={{ href: "/chats", label: "Chats" }} />
      <Suspense fallback={<Skeleton variant="card" count={3} />}>
        <Directory />
      </Suspense>
    </>
  );
}

function Directory() {
  const params = useSearchParams();
  return <GroupDirectory initialQuery={params.get("q") ?? ""} />;
}
