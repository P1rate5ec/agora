"use client";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { groups, requests } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { PageHeader } from "@/components/ui";
import { config } from "@/lib/config";
import { Glyph } from "@/components/Glyph";
import { GroupInvitations, JoinGroupForm } from "@/components/GroupMembership";
import { MyMembershipStates } from "@/components/groups/MembershipState";
import { NewGroupSheet } from "@/components/groups/NewGroupSheet";
import { ConnectionRows, YourGroupRows } from "@/components/groups/InboxRows";
import { ChatPrivacyNote } from "@/components/ChatPrivacyNote";
import { ChatList } from "@/components/ChatList";
import { Skeleton } from "@/components/kit";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import "@/styles/chats.css";

export default function ChatsPage() {
  return <Suspense fallback={<Skeleton variant="row" count={5} />}><Chats /></Suspense>;
}

function Chats() {
  const focus = useSearchParams()?.get("c") ?? null;
  const router = useRouter();
  const gs = useQuery(["groups", "mine"], () => groups.mine());
  const dms = useQuery(["connections"], () => requests.connections());
  const [creating, setCreating] = useState(false);
  const agentsOn = isEnabled(useFeatures().data, "agents");
  const actions = (
    <div className="row">
      <button type="button" className="btn btn-primary btn-sm" onClick={() => setCreating(true)} aria-haspopup="dialog">New group</button>
      <Link className="btn btn-sm" href="/groups/explore">Find a group</Link>
      <a className="kit-icon-btn kit-icon-btn-ghost" href={config.chatUrl} target="_blank" rel="noreferrer" aria-label="Open the chat app" title="Open the chat app">
        <Glyph k="open" />
      </a>
    </div>
  );
  return (
    <>
      <PageHeader title="Chats" subtitle="Your conversations and groups. Messages open in Agora chat."
        actions={<div className="kit-narrow-hide">{actions}</div>} />
      <ChatList focus={focus}
        intro={<>
          <div className="kit-tabs-after kit-narrow-only">{actions}</div>
          <ChatPrivacyNote />
          <GroupInvitations onJoined={() => invalidate(["groups"])} />
          <MyMembershipStates />
        </>}
        groupsTab={(convs, q) => (<>
          <YourGroupRows state={gs} conversations={convs} query={q} agentsOn={agentsOn} onNew={() => setCreating(true)} />
          <details className="inbox-section join-details">
            <summary className="btn btn-ghost btn-sm">Have an invite link?</summary>
            <JoinGroupForm />
          </details>
        </>)}
        directExtra={(convs, q) => <ConnectionRows state={dms} conversations={convs} query={q} />} />
      <NewGroupSheet open={creating} onClose={() => setCreating(false)} connections={dms.data ?? []} agentsOn={agentsOn}
        onCreated={(id) => { setCreating(false); invalidate(["groups"]); router.push(`/chats/${encodeURIComponent(id)}`); }} />
    </>
  );
}
