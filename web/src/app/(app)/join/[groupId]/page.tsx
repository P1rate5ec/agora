"use client";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { JoinGroupForm } from "@/components/GroupMembership";

/** Landing page of a shared group invite link (`/join/<group id>`, audit Kimi M10). Signed-out visitors are sent to
 * sign in and brought back here by the app shell. */
export default function JoinGroupPage() {
  const { groupId } = useParams<{ groupId: string }>();
  return (
    <>
      <PageHeader title="Join a group" subtitle="Someone shared a group invite link with you. Ask to join and a group admin will answer." />
      <JoinGroupForm initialRef={groupId ? decodeURIComponent(groupId) : ""} fromLink />
    </>
  );
}
