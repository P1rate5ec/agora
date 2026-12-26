"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { groups } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { ActionItem, ActionSheet, Avatar, EmptyState, ErrorState, IconButton, SectionHeading, Skeleton, SkeletonGroup, SkeletonShape,
  useTopBarBack, useTopBarTitle } from "@/components/kit";
import { GroupMembers } from "@/components/groups/GroupMembers";
import { copyGroupLink, LeaveGroupSheet } from "@/components/groups/GroupActions";
import { ShareUpdateSheet } from "@/components/groups/GroupShare";
import { AI_POLICY_CHIP, AiPolicyBadge, members as memberCount } from "@/components/groups/InboxRows";
import { AiConsentPrompt } from "@/components/groups/GroupAi";
import { channelUrl } from "@/lib/chatLinks";
import { ChatLink } from "@/components/chat/ChatLink";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { ChatPrivacyNote } from "@/components/ChatPrivacyNote";
import { GroupBots } from "@/components/bots/GroupBots";
import { GroupAiPanel } from "@/components/agents/GroupAiPanel";
import { MoreIcon } from "@/components/ChatList";
import { WhenEnabled } from "@/components/WhenEnabled";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import "@/styles/chats.css";

/** A group (B4): header, one "Open chat" button with an overflow menu, About, Members (five, then a sheet), the AI assistant and Bots.
 * Everything administrative lives behind "Manage group" (/chats/<id>/manage). "Open chat" opens the group's channel
 * (ChatLink: inside Agora, or in a new tab where that is switched off). */
export default function GroupPage() {
  const { groupId } = useParams<{ groupId: string }>();
  const g = useQuery(["groups", groupId], () => groups.get(groupId));
  const members = useQuery(["groups", groupId, "members"], () => groups.members(groupId));
  const features = useFeatures();
  const agentsOn = isEnabled(features.data, "agents");
  const [menu, setMenu] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [sharing, setSharing] = useState(false);
  useTopBarTitle("Group");
  useTopBarBack({ href: "/chats", label: "Chats" });

  // Gone, private or left is not a failure to retry (and the page does not say which of these it is).
  if (g.error && /not found/i.test(g.error)) {
    return <EmptyState glyph="group" title="Group not available" text="This group does not exist, or you are not a member."
      actions={[{ label: "Find a group", href: "/groups/explore" }, { label: "Back to chats", href: "/chats" }]} />;
  }
  if (g.error) return <ErrorState message={`Could not open this group: ${g.error}`} onRetry={g.reload} />;
  if (g.loading || !g.data) {
    return (
      <SkeletonGroup>
        <div className="ghead"><SkeletonShape variant="block" width={64} height={64} /><div className="kit-sk-lines"><SkeletonShape width="70%" height={20} /><SkeletonShape width="45%" /></div></div>
        <SkeletonShape variant="block" height={48} />
        <Skeleton variant="row" count={4} />
      </SkeletonGroup>
    );
  }
  const group = g.data;
  const admin = group.my_role === "admin";
  const manage = `/chats/${encodeURIComponent(group.id)}/manage`;
  const close = () => setMenu(false);
  return (
    <>
      <header className="ghead">
        <Avatar name={group.name} size="xl" kind="group" />
        <div className="ghead-main">
          <h1>{group.name}</h1>
          <div className="gcard-meta">
            <span className="small muted">{memberCount(group.member_count)}</span>
            <span className="chip">{group.visibility === "public" ? "Public" : "Private"}</span>
            {agentsOn && <AiPolicyBadge policy={group.ai_policy} />}
            {admin && <span className="chip">Admin</span>}
          </div>
        </div>
      </header>

      <div className="gprimary">
        {group.chat_channel_id ? (
          <ChatLink className="btn btn-primary gopen" url={channelUrl(group.chat_channel_id)}>Open chat</ChatLink>
        ) : (
          <button type="button" className="btn btn-primary gopen" disabled aria-describedby="gchat-state">Open chat</button>
        )}
        <IconButton label="More for this group" icon={MoreIcon} variant="outline" aria-haspopup="dialog" onClick={() => setMenu(true)} />
      </div>
      <div className="gprimary-meta">
        {group.chat_channel_id ? <ChatPrivacyNote compact />
          : <p id="gchat-state" className="gchat-state" role="status">This group&apos;s chat is not ready yet. Try again in a minute.</p>}
      </div>

      <ActionSheet open={menu} onClose={close} title={group.name}>
        {group.visibility === "public" && <ActionItem glyph="send" onClick={() => { close(); void copyGroupLink(group); }}>Copy group link</ActionItem>}
        {admin && <ActionItem glyph="send" href={`${manage}?open=links`}>Invite people</ActionItem>}
        <WhenEnabled module="governance"><ActionItem glyph="govern" href="/governance">Rules and governance</ActionItem></WhenEnabled>
        {admin && <ActionItem glyph="setup" href={manage}>Manage group</ActionItem>}
        <ActionItem glyph="write" onClick={() => { close(); setSharing(true); }}>Share an update on your feed</ActionItem>
        <ActionItem glyph="withdraw" danger onClick={() => { close(); setLeaving(true); }}>Leave group</ActionItem>
      </ActionSheet>
      <LeaveGroupSheet group={group} open={leaving} onClose={() => setLeaving(false)} />
      <ShareUpdateSheet group={group} open={sharing} onClose={() => setSharing(false)} />

      {(group.description || group.size_note || agentsOn) && (
        <section className="gsection" aria-labelledby="about-h">
          <SectionHeading id="about-h" glyph="discourse">About</SectionHeading>
          {group.description && <p className="gabout">{group.description}</p>}
          {group.size_note && <p className="small muted">{group.size_note}</p>}
          {agentsOn && <p className="small muted">{AI_POLICY_CHIP[group.ai_policy].help}</p>}
          {agentsOn && group.ai_policy !== "humans_only" && <AiConsentPrompt />}
          <WhenEnabled module="secondopinion"><div className="row"><SecondOpinionButton contextKind="group" contextId={group.id} groupId={group.id} /></div></WhenEnabled>
        </section>
      )}
      <GroupMembers state={members} groupId={group.id} canManage={admin} onChange={() => g.reload()} />
      <WhenEnabled module="agents"><GroupAiPanel group={group} consentShown /></WhenEnabled>
      <WhenEnabled module="bots"><GroupBots groupId={group.id} admin={admin} /></WhenEnabled>
    </>
  );
}
