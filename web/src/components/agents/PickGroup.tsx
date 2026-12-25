"use client";
// /group-assistant: choose one of your groups, then the same panel the group page shows.
import Link from "next/link";
import { useState } from "react";
import { groups } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit/Select";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { WhenEnabled } from "@/components/WhenEnabled";
import { GroupAiPanel } from "./GroupAiPanel";

export function PickGroup() {
  const mine = useApi(() => groups.mine());
  const [picked, setPicked] = useState("");
  return (
    <Async state={mine} empty={(d) => d.length === 0} emptyState={<EmptyState text="Join or make a group first." />}>
      {(list) => {
        const group = list.find((g) => g.id === picked);
        return (
          <div className="stack">
            <div className="field">
              <label htmlFor="ga-group">Group</label>
              <Select id="ga-group" value={picked} onChange={setPicked} placeholder="Choose a group" options={list.map((g) => ({ value: g.id, label: g.name }))} />
            </div>
            {group && (
              <>
                <GroupAiPanel key={group.id} group={group} />
                <WhenEnabled module="secondopinion"><div className="row"><SecondOpinionButton contextKind="group" contextId={group.id} groupId={group.id} /></div></WhenEnabled>
                <p className="small"><Link href={`/chats/${encodeURIComponent(group.id)}`}>Open the group page</Link></p>
              </>
            )}
          </div>
        );
      }}
    </Async>
  );
}
