"use client";
import { useState } from "react";
import { GroupPicker } from "@/components/FeatureScreen";
import { EmptyState, TabPanel, Tabs } from "@/components/kit";
import { governance } from "@/lib/api/governance";
import { groups } from "@/lib/api/groups";
import { getSession } from "@/lib/auth/session";
import { useApi } from "@/lib/useApi";
import { Disputes } from "./Disputes";
import { RulesCard } from "./RulesCard";
import { Votes, type Kind } from "./Votes";
import "@/styles/governance.css";

export function Governance({ group = "", disputes = false }: { group?: string; disputes?: boolean }) {
  const [groupId, setGroupId] = useState(group);
  return (
    <>
      <GroupPicker value={groupId} onChange={setGroupId} />
      {groupId ? <OneGroup key={groupId} groupId={groupId} first={disputes ? "disputes" : "votes"} />
        : <>{!disputes && <EmptyState glyph="govern" title="Choose a group" text="Every group has its own votes and rules." />}
          {/* A mediator helps groups they are not in, so disputes never hide behind the choice of a group. */}
          <Disputes groupId="" members={[]} /></>}
    </>
  );
}

type Tab = "votes" | "rules" | "disputes";
function OneGroup({ groupId, first }: { groupId: string; first: Tab }) {
  const [tab, setTab] = useState<Tab>(first);
  const [ask, setAsk] = useState<Kind | null>(null);
  const votes = useApi(() => governance.proposals(groupId), [groupId]);
  const charter = useApi(() => governance.charter(groupId), [groupId]);
  const members = useApi(() => groups.members(groupId), [groupId]);
  const me = getSession()?.userId;
  const admin = !!members.data?.some((m) => m.user_id === me && m.role === "admin");
  const waiting = votes.data?.filter((p) => p.status === "open" && !p.my_vote).length ?? 0;
  return (
    <>
      <Tabs base="gov" label="Governance" value={tab} onChange={(v) => setTab(v as Tab)}
        items={[{ id: "votes", label: "Votes", count: waiting }, { id: "rules", label: "Rules" }, { id: "disputes", label: "Disputes" }]} />
      <TabPanel base="gov" id={tab}>
        {tab === "votes" ? <Votes groupId={groupId} members={members.data ?? []} state={votes} ask={ask} onAsk={setAsk} />
          : tab === "rules" ? <RulesCard groupId={groupId} admin={admin} state={charter} onChangeRules={() => { setTab("votes"); setAsk("change_charter"); }} />
          : <Disputes groupId={groupId} members={members.data ?? []} />}
      </TabPanel>
    </>
  );
}
