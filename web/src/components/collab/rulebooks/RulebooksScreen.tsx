"use client";
import { useState } from "react";
import { useApi } from "@/lib/useApi";
import { GroupPicker } from "@/components/FeatureScreen";
import { ApiProblem } from "@/components/wave3/NotEnabled";
import { EmptyState, Skeleton } from "@/components/kit";
import { rulebooks } from "./api";
import { History, InForce, OpenVote } from "./VersionCards";
import { ProposeForm } from "./ProposeForm";
import { Titles } from "./Titles";

export const NOT_ADVICE = "Not legal advice. A rulebook is an agreement between your group\u2019s members about default shares. It is not law, "
  + "and it cannot override the rights of a university, employer or funder, such as an employment contract or a grant agreement.";

/** `group` comes from the address, so a notification opens the right group. */
export function RulebooksScreen({ group = "" }: { group?: string }) {
  const [groupId, setGroupId] = useState(group);
  return (
    <div className="stack">
      <p className="notice" role="note">{NOT_ADVICE}</p>
      <GroupPicker value={groupId} onChange={setGroupId} />
      {groupId ? <GroupRulebook key={groupId} groupId={groupId} />
        : <EmptyState compact title="Choose a group" text="Each group has its own rulebook." />}
    </div>
  );
}

export function GroupRulebook({ groupId }: { groupId: string }) {
  const [offset, setOffset] = useState(0);
  const state = useApi(() => rulebooks.overview(groupId, offset), [groupId, offset]);
  const projects = useApi(() => rulebooks.projects(groupId), [groupId]);
  if (state.error) return <ApiProblem error={state.error} what="Rulebooks" />;
  const o = state.data;
  if (!o) return <Skeleton variant="card" count={2} label="Loading rulebook" />;
  return (
    <>
      {o.active ? <InForce groupId={groupId} v={o.active} projects={projects.data ?? []} admin={o.my_role === "admin"} onChange={state.reload} />
        : <p className="card">Your group has no rulebook yet. Until it adopts one, whoever registers a title claims all of it unless they list other owners.</p>}
      {o.pending ? <OpenVote groupId={groupId} pending={o.pending} active={o.active} onChange={state.reload} />
        : <ProposeForm key={o.active?.id ?? "first"} groupId={groupId} active={o.active} projects={projects.data ?? []} onProposed={state.reload} />}
      <Titles groupId={groupId} />
      {o.total > 0 && <History o={o} offset={offset} onPage={setOffset} />}
    </>
  );
}
