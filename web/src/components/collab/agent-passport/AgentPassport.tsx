"use client";
import { useState } from "react";
import { passport } from "@/lib/api/passport";
import { featureBySlug } from "@/lib/features";
import { useApi } from "@/lib/useApi";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { PageHeader } from "@/components/ui";
import { TabPanel, Tabs } from "@/components/kit";
import { Approvals } from "./Approvals";
import { CheckPassport } from "./CheckPassport";
import { MyAgents } from "./MyAgents";
import { TermsTab } from "./TermsEditor";

const TABS = ["agents", "approvals", "terms", "check"] as const;
type Tab = (typeof TABS)[number];

export function AgentPassport({ start }: { start?: string | null }) {
  const f = featureBySlug("agent-passport")!;
  const [tab, setTab] = useState<Tab>(TABS.find((t) => t === start) ?? "agents");
  const mine = useApi(() => passport.agents(), []);
  const waiting = (mine.data?.agents ?? []).reduce((n, a) => n + (a.status === "active" ? a.approvals_waiting : 0), 0);
  return (
    <>
      <PageHeader title={f.label} subtitle={f.description} actions={<PreviewTag />} />
      <Tabs base="pass" label="Agent Passport" value={tab} onChange={(t) => setTab(t as Tab)} sticky items={[
        { id: "agents", label: "My agents" }, { id: "approvals", label: "Approvals", count: waiting || undefined }, { id: "terms", label: "Terms" }, { id: "check", label: "Check one" }]} />
      <TabPanel base="pass" id={tab}>
        {tab === "agents" && <MyAgents state={mine} onApprovals={() => setTab("approvals")} />}
        {tab === "approvals" && <Approvals onChanged={mine.reload} />}
        {tab === "terms" && <TermsTab />}
        {tab === "check" && <CheckPassport />}
      </TabPanel>
      <div style={{ marginTop: 16 }}><Notices items={f.notices} /></div>
    </>
  );
}
