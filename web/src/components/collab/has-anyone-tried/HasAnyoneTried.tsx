"use client";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { EmptyState, ErrorState, Select, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { ApiProblem } from "@/components/wave3/NotEnabled";
import { notEnabled } from "@/lib/api/wave3";
import { useApi } from "@/lib/useApi";
import { AskForm } from "./AskForm";
import { tally, type MyGroup, type Question } from "./client";
import { GroupInbox } from "./GroupInbox";
import { GroupNotes, GroupSettingsCard } from "./GroupRecords";
import { MyQuestions } from "./MyQuestions";

const VIEWS = ["ask", "mine", "answer", "group"] as const;
type View = (typeof VIEWS)[number];

function GroupPick({ groups, value, onChange }: { groups: MyGroup[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="field" style={{ marginBottom: 16 }}>
      <label htmlFor="hat-group">Group</label>
      <Select id="hat-group" value={value} onChange={onChange}
        options={groups.map((g) => ({ value: g.group_id, label: g.waiting ? `${g.name} (${g.waiting} waiting)` : g.name }))} />
    </div>
  );
}

/** "Has Anyone Tried This?": ask, my questions, my groups' inbox, and each group's notes and settings.
 * `?view=answer&group=<id>` opens a tab (notification links). */
export function HasAnyoneTried() {
  const params = useSearchParams();
  const asked = params.get("view") as View | null;
  const [view, setView] = useState<View>(asked && VIEWS.includes(asked) ? asked : "ask");
  const [picked, setPicked] = useState(params.get("group") ?? "");
  const [replacing, setReplacing] = useState<Question | null>(null);
  const state = useApi(() => tally.groups(), []);
  const groups = state.data ?? [];
  const group = groups.find((g) => g.group_id === picked) ?? groups.find((g) => g.waiting) ?? groups[0];
  const waiting = groups.reduce((n, g) => n + g.waiting, 0);
  if (state.error && notEnabled(state.error)) return <ApiProblem error={state.error} what="Has Anyone Tried This?" />;
  const go = (v: string) => { if (v !== "ask") setReplacing(null); setView(v as View); };
  const withGroup = (render: (g: MyGroup) => React.ReactNode) => (
    state.error ? <ErrorState message={state.error} onRetry={state.reload} compact />
      : !state.data ? <Skeleton variant="card" count={2} />
      : !group ? <EmptyState glyph="group" title="You are not in a group yet" text="Groups answer questions. Join or start one first." actions={[{ label: "Find a group", href: "/chats" }]} />
      : <>{groups.length > 1 ? <GroupPick groups={groups} value={group.group_id} onChange={setPicked} /> : <p className="muted">Group: {group.name}</p>}{render(group)}</>
  );
  return (
    <>
      <Tabs base="hat" label="Has Anyone Tried This?" value={view} onChange={go} sticky items={[
        { id: "ask", label: "Ask" }, { id: "mine", label: "My questions" },
        { id: "answer", label: "Answer", count: waiting || undefined }, { id: "group", label: "Our group" }]} />
      <TabPanel base="hat" id={view}>
        <div style={{ marginTop: 16 }}>
          {view === "ask" && <AskForm key={replacing?.id ?? "new"} replacing={replacing} onAsked={() => { setReplacing(null); setView("mine"); }}
            onCancel={replacing ? () => go("mine") : undefined} />}
          {view === "mine" && <MyQuestions onReword={(q) => { setReplacing(q); setView("ask"); }} onAsk={() => go("ask")} />}
          {view === "answer" && withGroup((g) => <GroupInbox group={g} onDecided={state.reload} />)}
          {view === "group" && withGroup((g) => <div className="stack"><GroupNotes group={g} /><GroupSettingsCard group={g} onSaved={state.reload} /></div>)}
        </div>
      </TabPanel>
    </>
  );
}
