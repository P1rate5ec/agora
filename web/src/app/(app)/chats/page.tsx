"use client";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { groups, requests } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { PageHeader } from "@/components/ui";
import { GroupInvitations, JoinGroupForm } from "@/components/GroupMembership";
import { MyMembershipStates } from "@/components/groups/MembershipState";
import { NewGroupSheet } from "@/components/groups/NewGroupSheet";
import { ConnectionRows, YourGroupRows } from "@/components/groups/InboxRows";
import { ChatList } from "@/components/ChatList";
import { ActionItem, BottomSheet, Fab, Skeleton } from "@/components/kit";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import "@/styles/chats.css";

export default function ChatsPage() {
  return <Suspense fallback={<Skeleton variant="row" count={5} />}><Chats /></Suspense>;
}

/** Chats (M6): on phones the tabs sit under the top bar, then search + overflow, then the conversations. "New group"
 * is the floating button on phones and the header button on desktop; "Find a group" and "Join with a link" live in the
 * overflow sheet next to the search field. */
function Chats() {
  const focus = useSearchParams()?.get("c") ?? null;
  const router = useRouter();
  const gs = useQuery(["groups", "mine"], () => groups.mine());
  const dms = useQuery(["connections"], () => requests.connections());
  const [creating, setCreating] = useState(false);
  const [joining, setJoining] = useState(false);
  const agentsOn = isEnabled(useFeatures().data, "agents");
  return (
    <>
      <PageHeader title="Chats" subtitle="Your conversations and groups."
        actions={<div className="kit-narrow-hide">
          <button type="button" className="btn btn-primary btn-sm" onClick={() => setCreating(true)} aria-haspopup="dialog">New group</button>
        </div>} />
      <ChatList focus={focus}
        intro={<>
          <GroupInvitations onJoined={() => invalidate(["groups"])} />
          <MyMembershipStates />
        </>}
        menu={(close) => (<>
          <ActionItem glyph="new" onClick={() => { close(); setCreating(true); }}>New group</ActionItem>
          <ActionItem glyph="group" href="/groups/explore">Find a group</ActionItem>
          <ActionItem glyph="send" onClick={() => { close(); setJoining(true); }}>Join with an invite link</ActionItem>
        </>)}
        groupsTab={(convs, q) => (
          <YourGroupRows state={gs} conversations={convs} query={q} agentsOn={agentsOn} onNew={() => setCreating(true)} />
        )}
        directExtra={(convs, q) => <ConnectionRows state={dms} conversations={convs} query={q} />} />
      <Fab label="New group" icon="new" className="chats-fab" onClick={() => setCreating(true)} />
      <BottomSheet open={joining} onClose={() => setJoining(false)} title="Join with an invite link" size="auto" width={520}>
        <JoinGroupForm />
      </BottomSheet>
      <NewGroupSheet open={creating} onClose={() => setCreating(false)} connections={dms.data ?? []} agentsOn={agentsOn}
        onCreated={(id) => { setCreating(false); invalidate(["groups"]); router.push(`/chats/${encodeURIComponent(id)}`); }} />
    </>
  );
}
