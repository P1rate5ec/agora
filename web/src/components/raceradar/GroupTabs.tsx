"use client";
/** Shared by Race Radar and Near-Miss: pick one of my groups, then a tab. Both are kept in the address, so a
 * notification link (?group=&tab=) opens the right place, also while the page is already open. */
import { useCallback, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { groups, type Group } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { Select, TabPanel, Tabs, type TabItem } from "@/components/kit";
import { ownGroups } from "@/components/datafinder/ownGroups";
import { useFollowed } from "@/components/discovery/parts";
import { Async, EmptyState } from "@/components/ui";

export function GroupTabs({ base, label, tabs, children }: {
  base: string; label: string; tabs: TabItem[]; children: (group: Group, tab: string, go: (tab: string) => void) => ReactNode;
}) {
  const params = useSearchParams();
  const mine = useApi(() => groups.mine(), []);
  const [groupId, setGroupId] = useFollowed(params.get("group") ?? "");
  const [tab, setTab] = useFollowed(tabs.some((t) => t.id === params.get("tab")) ? params.get("tab")! : tabs[0]!.id);
  const remember = useCallback((g: string, t: string) => {
    if (typeof window !== "undefined") window.history.replaceState(null, "", `?group=${encodeURIComponent(g)}&tab=${t}`);
  }, []);
  return (
    <Async state={mine} empty={(l) => ownGroups(l).length === 0} emptyState={
      <EmptyState k="group" title="You are not in a group yet" text={`${label} works for a group.`}
        actions={[{ label: "Create or find a group", href: "/chats" }]} />}>
      {(all) => {
        const list = ownGroups(all);
        const group = list.find((g) => g.id === groupId) ?? list[0]!;
        const go = (t: string) => { setTab(t); remember(group.id, t); };
        return (
          <>
            <div className="field" style={{ maxWidth: 420 }}>
              <label htmlFor={`${base}-group`}>Group</label>
              <Select id={`${base}-group`} value={group.id} options={list.map((g) => ({ value: g.id, label: g.name }))}
                onChange={(g) => { setGroupId(g); remember(g, tab); }} />
            </div>
            <Tabs base={base} label={label} items={tabs} value={tab} onChange={go} sticky />
            <TabPanel base={base} id={tab}>
              <div key={`${group.id}:${tab}`} className="stack nmr">{children(group, tab, go)}</div>
            </TabPanel>
          </>
        );
      }}
    </Async>
  );
}
