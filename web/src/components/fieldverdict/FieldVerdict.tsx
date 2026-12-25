"use client";
import { useState } from "react";
import { fieldVerdict } from "@/lib/api/fieldVerdict";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { TabPanel, Tabs } from "@/components/kit";
import { Conflicts } from "./Conflicts";
import { Judge } from "./Judge";
import { MyQuestions } from "./MyQuestions";
import { Rankings } from "./Rankings";

const TABS = ["judge", "rankings", "questions", "conflicts"] as const;
type Tab = (typeof TABS)[number];

export function FieldVerdict({ start }: { start: string | null }) {
  const [tab, setTab] = useState<Tab>(TABS.find((t) => t === start) ?? "judge");
  const me = useApi(() => fieldVerdict.me(), []);
  return (
    <div className="stack">
      <Tabs base="fv" label="Field Verdict" value={tab} onChange={(t) => setTab(t as Tab)} items={[{ id: "judge", label: "Judge" }, { id: "rankings", label: "Rankings" }, { id: "questions", label: "My questions" }, { id: "conflicts", label: "Conflicts" }]} />
      <TabPanel base="fv" id={tab}>
        <Async state={me}>
          {(m) => (tab === "judge" ? <Judge me={m} onChange={me.reload} toQuestions={() => setTab("questions")} /> : tab === "rankings" ? <Rankings mine={m.verified_fields} />
            : tab === "questions" ? <MyQuestions me={m} onChange={me.reload} /> : <Conflicts me={m} setMe={me.setData} />)}
        </Async>
      </TabPanel>
    </div>
  );
}
