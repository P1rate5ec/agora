"use client";
import { account, groups } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, PageHeader } from "@/components/ui";
import { TabPanel, Tabs } from "@/components/kit";
import { workspaces, type Features, type Workspace } from "./api";
import { CostsTab } from "./CostsTab";
import { DangerTab } from "./DangerTab";
import { DevicesTab } from "./DevicesTab";
import { OverviewTab } from "./OverviewTab";
import type { TabProps } from "./Parts";
import { PeopleTab } from "./PeopleTab";
import { StorageTab } from "./StorageTab";
import { ToolsTab } from "./ToolsTab";
import { isOver, stateWords, statusTone } from "./words";

const TABS: [string, string][] = [["overview", "Overview"], ["people", "People and keys"], ["storage", "Storage"], ["devices", "Devices"], ["costs", "Costs"], ["tools", "Tools"], ["danger", "Danger zone"]];

function tabsFor(ws: Workspace, features: Features): [string, string][] {
  if (ws.state === "ended" || ws.state === "detached") return TABS.slice(0, 1);
  return TABS.filter(([id]) => (id !== "storage" || features.storage) && (id !== "devices" || ws.access !== "public") && (id !== "tools" || ws.os !== "windows")
    && (id !== "costs" || ws.provider !== "own_server") && (ws.state !== "ending" || id === "overview" || id === "costs"));
}

export function WorkspacePage({ id, tab, onTab, onGone }: { id: string; tab: string; onTab: (t: string) => void; onGone: () => void }) {
  const state = useApi(async () => {
    const [ws, mine, me] = await Promise.all([workspaces.get(id), workspaces.mine(), account.me()]);
    const members = await groups.members(ws.group_id);
    return { ws, features: mine.features, row: mine.groups.find((g) => g.group_id === ws.group_id), me: me.user_id, members };
  }, [id]);
  const d = state.data;
  return (
    <>
      <PageHeader title={d?.row?.group_name ?? "Workspace"} subtitle={d ? `Workspace: ${d.ws.template_label}` : undefined}
        back={{ href: "/workspaces", label: "Workspaces" }} actions={<PreviewTag />} />
      <Async state={state} skeleton="card">
        {({ ws, features, row, me, members }) => {
          const role = row?.role ?? "member";
          const items = tabsFor(ws, features);
          const now = items.some(([k]) => k === tab) ? tab : "overview";
          const words = stateWords(ws, role === "admin");
          const props: TabProps = { ws, me, role, groupName: row?.group_name ?? "", members, reload: () => { state.reload(); if (isOver(ws.state)) onGone(); } };
          return (
            <>
              <section className="card stack" aria-label="Status" aria-live="polite">
                <div className="row"><span className={statusTone(ws.state)}>{words.label}</span><button type="button" className="btn btn-sm btn-ghost" disabled={state.fetching} onClick={state.reload}>Refresh</button></div>
                <p>{words.now}</p>
                {words.todo && <p className="ws-next"><strong>Next:</strong> {words.todo}</p>}
              </section>
              <Tabs className="ws-tabs" base="ws" label="Workspace" items={items.map(([k, label]) => ({ id: k, label }))} value={now} onChange={onTab} />
              <TabPanel base="ws" id={now}>
                {now === "overview" && <OverviewTab {...props} />}
                {now === "people" && <PeopleTab {...props} />}
                {now === "storage" && <StorageTab {...props} />}
                {now === "devices" && <DevicesTab {...props} />}
                {now === "costs" && <CostsTab {...props} sponsors={features.sponsors} />}
                {now === "tools" && <ToolsTab {...props} />}
                {now === "danger" && <DangerTab {...props} />}
              </TabPanel>
            </>
          );
        }}
      </Async>
    </>
  );
}
