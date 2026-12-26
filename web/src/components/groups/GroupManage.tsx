"use client";
// Manage group (B4): admin tools as a list of rows, grouped Members / Privacy / AI / Danger zone, each opening its own
// sheet. Nothing here is new: invite links, visibility, inviting a connection, join requests, members (remove / ban,
// each confirmed), bans, the AI policy (agents module only) and leaving, moved off the group page.
import type { ReactNode } from "react";
import { useState } from "react";
import type { AiPolicy, Group, GroupMember, GroupVisibility } from "@/lib/api/groups";
import type { ApiState } from "@/lib/useApi";
import { ActionItem, ActionList, BottomSheet, SectionHeading } from "@/components/kit";
import { InviteConnection, JoinRequests, useJoinRequests } from "@/components/GroupMembership";
import { GroupVisibilityForm, InviteLinks } from "./InviteLinks";
import { GroupBans } from "./GroupBans";
import { MembersSheet } from "./GroupMembers";
import { ArchiveGroupSheet, LeaveGroupSheet } from "./GroupActions";
import { GroupRecognition } from "./GroupRecognition";
import { AI_POLICY_CHIP } from "./InboxRows";
import { AiPolicyForm } from "./GroupAi";
import { ConnectedAiPanel } from "@/components/connectai/ConnectedAiPanel";
import "@/styles/chats.css";

export type ManageSheet = "links" | "invite" | "requests" | "members" | "bans" | "privacy" | "ai" | "recognition";
const TITLES: Record<ManageSheet, string> = {
  links: "Invite links", invite: "Invite a connection", requests: "Join requests", members: "Members", bans: "Banned people",
  privacy: "Who can find this group", ai: "AI policy", recognition: "Reputation in this group",
};

function Trail({ children }: { children: ReactNode }) {
  return <span className="gmanage-trail">{children}<span aria-hidden="true" className="gmanage-chev">›</span></span>;
}

export function GroupManage({ group, members, agentsOn, reputationOn = false, initial = null, onGroupChange }: {
  group: Group; members: ApiState<GroupMember[]>; agentsOn: boolean; reputationOn?: boolean; initial?: ManageSheet | null;
  onGroupChange: (patch: Partial<Group>) => void;
}) {
  const [open, setOpen] = useState<ManageSheet | null>(initial);
  const [leaving, setLeaving] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [bansKey, setBansKey] = useState(0);
  const reqs = useJoinRequests(group.id);
  const close = () => setOpen(null);
  const n = members.data?.length ?? group.member_count;
  const pending = reqs.data?.length ?? 0;
  const vis: GroupVisibility = group.visibility ?? "private";
  const memberChanged = () => { members.reload(); setBansKey((k) => k + 1); };

  return (
    <div className="gmanage-page">
      <section className="gsection" aria-labelledby="gm-members">
        <SectionHeading id="gm-members" glyph="group">Members</SectionHeading>
        <ActionList className="gmanage">
          <ActionItem glyph="group" onClick={() => setOpen("members")} trailing={<Trail>{n}</Trail>}>Members<span className="gopt-help">Make an admin, remove or ban someone</span></ActionItem>
          <ActionItem glyph="wait" onClick={() => setOpen("requests")} trailing={<Trail>{pending > 0 ? <span className="inbox-badge">{pending}</span> : null}</Trail>}>Join requests</ActionItem>
          <ActionItem glyph="bond" onClick={() => setOpen("invite")} trailing={<Trail>{null}</Trail>}>Invite a connection</ActionItem>
          <ActionItem glyph="send" onClick={() => setOpen("links")} trailing={<Trail>{null}</Trail>}>Invite links</ActionItem>
          <ActionItem glyph="block" onClick={() => setOpen("bans")} trailing={<Trail>{null}</Trail>}>Banned people</ActionItem>
        </ActionList>
      </section>
      <section className="gsection" aria-labelledby="gm-privacy">
        <SectionHeading id="gm-privacy" glyph="private">Privacy</SectionHeading>
        <ActionList className="gmanage">
          <ActionItem glyph="private" onClick={() => setOpen("privacy")} trailing={<Trail>{vis === "public" ? "Public" : "Private"}</Trail>}>Who can find this group</ActionItem>
          {agentsOn && (
            <ActionItem glyph="machine" onClick={() => setOpen("ai")} trailing={<Trail>{AI_POLICY_CHIP[group.ai_policy].text}</Trail>}>AI policy</ActionItem>
          )}
          {reputationOn && (
            <ActionItem glyph="honor" onClick={() => setOpen("recognition")} trailing={<Trail>{null}</Trail>}>Reputation in this group</ActionItem>
          )}
        </ActionList>
      </section>
      <section className="gsection gdanger" aria-labelledby="gm-danger">
        <SectionHeading id="gm-danger" glyph="danger">Danger zone</SectionHeading>
        <ActionList className="gmanage">
          <ActionItem glyph="withdraw" danger onClick={() => setLeaving(true)}>Leave group</ActionItem>
          <ActionItem glyph="danger" danger onClick={() => setArchiving(true)}>Archive group<span className="gopt-help">Close it for everyone</span></ActionItem>
        </ActionList>
      </section>

      <MembersSheet open={open === "members"} onClose={close} members={members.data ?? []} groupId={group.id} canManage onChange={memberChanged} />
      <BottomSheet open={open !== null && open !== "members"} onClose={close} title={open ? TITLES[open] : ""} size="auto" width={560}>
        {open === "links" && <InviteLinks groupId={group.id} />}
        {open === "invite" && <InviteConnection groupId={group.id} members={members.data ?? []} />}
        {open === "requests" && <JoinRequests groupId={group.id} state={reqs} onChange={memberChanged} />}
        {open === "bans" && <GroupBans groupId={group.id} reloadKey={bansKey} />}
        {open === "privacy" && <GroupVisibilityForm groupId={group.id} initial={vis} onSaved={(v) => onGroupChange({ visibility: v })} />}
        {open === "recognition" && <GroupRecognition groupId={group.id} />}
        {open === "ai" && <AiPolicyForm groupId={group.id} initial={group.ai_policy} canEdit
          onSaved={(p: AiPolicy) => onGroupChange({ ai_policy: p })} />}
        {open === "ai" && <ConnectedAiPanel groupId={group.id} />}
      </BottomSheet>
      <LeaveGroupSheet group={group} open={leaving} onClose={() => setLeaving(false)} />
      <ArchiveGroupSheet group={group} open={archiving} onClose={() => setArchiving(false)} />
    </div>
  );
}
