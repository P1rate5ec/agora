"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { agents, bots, groups } from "@/lib/api";
import type { AiPolicy } from "@/lib/api/groups";
import { useApi, useQuery } from "@/lib/useApi";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { Avatar, ErrorState, Skeleton, SkeletonGroup, SkeletonShape, useTopBarTitle } from "@/components/kit";
import { GroupMembers } from "@/components/groups/GroupMembers";
import { LeaveGroup, ShareGroupButton } from "@/components/groups/GroupActions";
import { AI_POLICY_CHIP, members as memberCount } from "@/components/groups/InboxRows";
import "@/styles/chats.css";
import { channelUrl } from "@/lib/chatLinks";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { GroupAdminPanel } from "@/components/GroupMembership";
import { AiPolicyOptIns } from "@/components/AiPolicyOptIns";
import { ChatPrivacyNote } from "@/components/ChatPrivacyNote";
import { BotDmButton } from "@/components/BotDmButton";
import { WhenEnabled } from "@/components/WhenEnabled";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";

export default function GroupPage() {
  const { groupId } = useParams<{ groupId: string }>();
  const g = useQuery(["groups", groupId], () => groups.get(groupId));
  const members = useQuery(["groups", groupId, "members"], () => groups.members(groupId));
  const features = useFeatures();
  const agentsOn = isEnabled(features.data, "agents");
  useTopBarTitle(g.data?.name ?? "Group");

  if (g.error) return <ErrorState message={`Could not open this group: ${g.error}`} onRetry={g.reload} />;
  if (g.loading || !g.data) {
    return (
      <SkeletonGroup>
        <div className="ghead"><SkeletonShape variant="avatar" width={88} height={88} /><div style={{ flex: 1 }}><SkeletonShape width="60%" /><SkeletonShape width="40%" /></div></div>
        <Skeleton variant="row" count={3} />
      </SkeletonGroup>
    );
  }
  const group = g.data;
  const chip = AI_POLICY_CHIP[group.ai_policy];
  return (
    <>
      <header className="ghead">
        <Avatar name={group.name} size="xl" className="inbox-tile" />
        <div style={{ minWidth: 0 }}>
          <h1>{group.name}</h1>
          <div className="gcard-meta">
            <span className="small muted">{memberCount(group.member_count)}</span>
            <span className="chip">{group.visibility === "public" ? "Public" : "Private"}</span>
            {agentsOn && <span className={chip.cls}>{chip.text}</span>}
            {group.my_role === "admin" && <span className="chip">Admin</span>}
          </div>
          {group.description && <p className="ghead-desc">{group.description}</p>}
        </div>
      </header>
      <div className="gacts">
        {group.chat_channel_id && <a className="btn btn-primary" href={channelUrl(group.chat_channel_id)} target="_blank" rel="noreferrer">Open in chat</a>}
        <ShareGroupButton group={group} />
        <WhenEnabled module="governance"><Link className="btn" href="/governance">Rules &amp; governance</Link></WhenEnabled>
        <WhenEnabled module="secondopinion"><SecondOpinionButton contextKind="group" contextId={group.id} groupId={group.id} /></WhenEnabled>
      </div>
      <ChatPrivacyNote />
      {group.size_note && <p className="small muted">{group.size_note}</p>}
      <div className="gstack">
        <GroupMembers state={members} />
        <WhenEnabled module="bots"><BotsSection groupId={group.id} /></WhenEnabled>
      </div>
      {group.my_role === "admin" && <GroupAdminPanel groupId={group.id} members={members.data ?? []} onChange={members.reload} visibility={group.visibility ?? "private"} />}
      {/* AI agents in groups are the agents module: no AI policy to set while it is off. */}
      {agentsOn && <AiPolicyForm groupId={group.id} initial={group.ai_policy} canEdit={group.my_role === "admin"} />}
      <LeaveGroup group={group} />
    </>
  );
}

/** Bots installed in the group (the bots module; mounted only while it is on). */
function BotsSection({ groupId }: { groupId: string }) {
  const bs = useQuery(["bots", groupId], () => bots.forGroup(groupId));
  return (
    <section className="card" aria-labelledby="bots-h">
      <h2 id="bots-h">Bots</h2>
      <Async state={bs} empty={(d) => d.length === 0} skeleton="row" emptyState={<EmptyState compact k="machine" text="No bots in this group." />}>
        {(list) => (
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {list.map((b) => (
              <li key={b.id}>
                <div className="row"><strong>{b.name}</strong><span className="tag">{b.label}</span>{b.status !== "active" ? <StatusTag status={b.status} /> : <BotDmButton botId={b.id} botName={b.name} />}</div>
                <span className="small muted">{b.description}</span>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </section>
  );
}

function AiPolicyForm({ groupId, initial, canEdit }: { groupId: string; initial: AiPolicy; canEdit: boolean }) {
  const [p, setP] = useState<AiPolicy>(initial);
  const [msg, setMsg] = useState<string | null>(null);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      await groups.setAiPolicy(groupId, p);
      setMsg("AI policy saved.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not save");
    }
  }
  return (
    <form className="card stack" style={{ marginTop: 16 }} onSubmit={save} aria-labelledby="ai-h">
      <h2 id="ai-h">AI policy</h2>
      <p className="small muted">AI agents are always labelled and never act for a person without approval.</p>
      <AiPolicyOptIns idPrefix="ai" value={p} onChange={setP} disabled={!canEdit} />
      {initial !== "humans_only" && <AiConsentPrompt />}
      {canEdit ? <div className="row"><button className="btn btn-primary btn-sm" type="submit">Save policy</button></div>
        : <p className="small muted">Only group admins can change this.</p>}
      {msg && <p role="status" className="small muted">{msg}</p>}
    </form>
  );
}

/** Review safety #5: joining a group that allows AI is not consent. AI reads a member's messages only after they
 * turn AI features on themselves, so members who have not are told here and pointed to the switch. */
function AiConsentPrompt() {
  const st = useApi(() => agents.settings(), []);  // not cached: reflects a change made in Settings
  if (st.loading || st.error || !st.data || st.data.ai_opt_in) return null;
  return (
    <p className="small muted" data-testid="ai-consent-prompt">
      AI in this group does not read your messages, because you have not turned AI features on.{" "}
      <Link href="/settings#ai">Turn AI features on in Settings</Link> if you want it to.
    </p>
  );
}
