"use client";
import { useCallback, useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { useApi } from "@/lib/useApi";
import { DataTab } from "./DataTab";
import { MembersTab } from "./MembersTab";
import { ModelsTab } from "./ModelsTab";
import { RoundsTab } from "./RoundsTab";
import { VotesTab } from "./VotesTab";
import { coops, type Coop } from "./client";
import { LIST, Part, RulesView } from "./parts";
import { TODO, mySeat, records, type Tab } from "./words";
import { ReportContent } from "@/components/ReportContent";

const TABS: [Tab, string][] = [["overview", "Overview"], ["votes", "Votes"], ["data", "Data"], ["rounds", "Training"], ["models", "Models"], ["members", "Groups"]];
const BASE = "coop";

export interface TabProps { coop: Coop; changed: () => void; go: (t: Tab) => void }

export function CoopView({ coopId, start = null }: { coopId: string; start?: string | null }) {
  const state = useApi(() => coops.get(coopId), [coopId]);
  const [tab, setTab] = useState<Tab>(() => TABS.find(([t]) => t === start)?.[0] ?? "overview");
  const reload = state.reload;
  const changed = useCallback(() => reload(), [reload]);
  const gone = state.error === "feature not enabled";
  const missing = !gone && !!state.error && /not found/i.test(state.error);
  return (
    <div className="stack">
      <PageHeader title={state.data?.name ?? "Co-op"} back={{ href: "/co-op-model", label: "Co-op Model" }} actions={<PreviewTag />} />
      {gone ? <p className="notice" role="status">Co-op Model is not switched on here yet.</p> : missing ? (
        <EmptyState title="This co-op is not open to you" text="It may not exist, or your group is not in it any more. Only the representatives and admins of its groups can open it." />
      ) : (
        <Async state={state}>
          {(coop) => {
            const count = (t: Tab) => coop.todo.filter((x) => TODO[x.kind].tab === t).length;
            const p = { coop, changed, go: setTab };
            return (
              <div className="stack">
                {coop.status === "closed" && <p className="alert" role="status">This co-op is closed. You can still read everything, and released models keep their owners.</p>}
                <Tabs base={BASE} label="Parts of the co-op" value={tab} onChange={(t) => setTab(t as Tab)}
                  items={TABS.map(([id, label]) => ({ id, label, count: id === "overview" ? undefined : count(id) }))} />
                <TabPanel base={BASE} id={tab}>
                  {tab === "overview" && <Overview {...p} />}
                  {tab === "votes" && <VotesTab {...p} />}
                  {tab === "data" && <DataTab {...p} />}
                  {tab === "rounds" && <RoundsTab {...p} />}
                  {tab === "models" && <ModelsTab {...p} />}
                  {tab === "members" && <MembersTab {...p} />}
                </TabPanel>
              </div>
            );
          }}
        </Async>
      )}
    </div>
  );
}

function Overview({ coop, go }: TabProps) {
  const seat = mySeat(coop);
  const kinds = [...new Set(coop.todo.map((t) => t.kind))];
  const active = coop.members.filter((m) => m.status === "active");
  const total = active.reduce((a, m) => a + m.units, 0);
  return (
    <div className="stack">
      <Part title="What needs you">
        {kinds.length === 0
          ? <p className="muted">Nothing right now.{coop.status === "active" && seat ? " You get an alert when something changes." : ""}</p>
          : (
            <ul className="stack" style={LIST}>
              {kinds.map((k) => (
                <li key={k} className="spread"><span>{TODO[k].text}</span>
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => go(TODO[k].tab)}>{TODO[k].button}</button></li>
              ))}
            </ul>
          )}
        {!seat && <p className="small muted">You run a group in this co-op but do not represent it, so you can read here but not vote.</p>}
      </Part>
      <Part title="About this co-op">
        {coop.purpose && <p style={{ overflowWrap: "anywhere" }}>{coop.purpose}</p>}
        <dl className="kv">
          <div><dt>Groups</dt><dd>{active.length ? active.map((m) => m.group_name).join(", ") : "None any more"}</dd></div>
          {seat && <div><dt>You speak for</dt><dd>{seat.group_name}</dd></div>}
          <div><dt>Checked data</dt><dd>{records(total)}</dd></div>
          {coop.base_model && <div><dt>Starts from</dt><dd>{coop.base_model}</dd></div>}
        </dl>
      </Part>
      <div className="row"><ReportContent surface="coopmodel:coop" id={coop.id} what="this co-op" /></div>
      <Part title={`The rules (version ${coop.rulebook_version})`}>
        <RulesView rules={coop.rulebook} />
        <p className="notice" role="note">{coop.statement}</p>
      </Part>
    </div>
  );
}
