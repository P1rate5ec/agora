"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { bots, groups } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { StatusTag } from "@/components/ui";
import { ActionItem, ActionSheet, Avatar, EmptyState, ErrorState, IconButton, SectionHeading, Skeleton, SkeletonGroup, SkeletonShape,
  useTopBarBack, useTopBarTitle } from "@/components/kit";
import { GroupMembers } from "@/components/groups/GroupMembers";
import { copyGroupLink, LeaveGroupSheet } from "@/components/groups/GroupActions";
import { ShareUpdateSheet } from "@/components/groups/GroupShare";
import { AI_POLICY_CHIP, AiPolicyBadge, members as memberCount } from "@/components/groups/InboxRows";
import { AiConsentPrompt } from "@/components/groups/GroupAi";
import { channelUrl } from "@/lib/chatLinks";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { ChatPrivacyNote } from "@/components/ChatPrivacyNote";
import { BotDmButton } from "@/components/BotDmButton";
import { MoreIcon } from "@/components/ChatList";
import { WhenEnabled } from "@/components/WhenEnabled";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import "@/styles/chats.css";

/** A group (B4): header, one "Open chat" button with an overflow menu, About, Members (five, then a sheet) and Bots.
 * Everything administrative lives behind "Manage group" (/chats/<id>/manage). The chat itself is a separate,
 * Agora-themed web app: "Open chat" opens the group's channel there in a new tab. */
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

  if (g.error) return <ErrorState message={`Could not open this group: ${g.error}`} onRetry={g.reload} />;
  if (g.loading || !g.data) {
    return (
      <SkeletonGroup>
        <div className="ghead"><SkeletonShape variant="avatar" width={72} height={72} /><div style={{ flex: 1 }}><SkeletonShape width="60%" /><SkeletonShape width="40%" /></div></div>
        <SkeletonShape width="100%" height={48} />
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
          <a className="btn btn-primary gopen" href={channelUrl(group.chat_channel_id)} target="_blank" rel="noreferrer">
            Open chat<span className="sr-only"> (opens in a new tab)</span>
          </a>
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
          <SectionHeading id="about-h" glyph="know">About</SectionHeading>
          {group.description && <p className="gabout">{group.description}</p>}
          {group.size_note && <p className="small muted">{group.size_note}</p>}
          {agentsOn && <p className="small muted">{AI_POLICY_CHIP[group.ai_policy].help}</p>}
          {agentsOn && group.ai_policy !== "humans_only" && <AiConsentPrompt />}
          <WhenEnabled module="secondopinion"><div className="row"><SecondOpinionButton contextKind="group" contextId={group.id} groupId={group.id} /></div></WhenEnabled>
        </section>
      )}
      <GroupMembers state={members} groupId={group.id} canManage={admin} onChange={() => g.reload()} />
      <WhenEnabled module="bots"><BotsSection groupId={group.id} /></WhenEnabled>
    </>
  );
}

/** Bots installed in the group (the bots module; mounted only while it is on). */
function BotsSection({ groupId }: { groupId: string }) {
  const bs = useQuery(["bots", groupId], () => bots.forGroup(groupId));
  return (
    <section className="gsection" aria-labelledby="bots-h">
      <SectionHeading id="bots-h" glyph="auto">Bots</SectionHeading>
      {bs.error ? <ErrorState compact message={bs.error} onRetry={bs.reload} />
        : bs.loading || !bs.data ? <Skeleton variant="row" count={2} />
          : bs.data.length === 0 ? <EmptyState compact glyph="auto" title="No bots in this group" />
            : (
              <ul className="mlist">
                {bs.data.map((b) => (
                  <li key={b.id} className="mrow gbot">
                    <Avatar name="" kind="agent" size="md" />
                    <div className="gbot-main">
                      <strong>{b.name}</strong> <span className="tag">{b.label}</span>
                      <p className="small muted flush">{b.description}</p>
                    </div>
                    {b.status !== "active" ? <StatusTag status={b.status} /> : <BotDmButton botId={b.id} botName={b.name} />}
                  </li>
                ))}
              </ul>
            )}
    </section>
  );
}
