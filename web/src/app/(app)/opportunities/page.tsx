"use client";
import { Suspense, useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { PagedList, useTab } from "@/components/missingpiece/common";
import { OpportunityCard } from "@/components/missingpiece/OpportunityCard";
import { MyTeams, ShareOpportunity, TeamInvites } from "@/components/missingpiece/Teams";
import { opportunities } from "@/lib/api/missingpiece";

const TABS = ["calls", "invites", "teams", "mine", "share"] as const;

export default function OpportunitiesPage() {
  return <Suspense fallback={<Skeleton variant="card" count={3} />}><Screen /></Suspense>;
}

function Screen() {
  const [tab, setTab] = useTab(TABS, "calls");
  const [version, setVersion] = useState(0);
  const changed = () => setVersion((v) => v + 1);
  return (
    <div className="mp">
      <PageHeader title="Opportunities" subtitle="Grants, calls and jobs, closest to your work first. Find a team for one in a minute." actions={<PreviewTag />} />
      <Tabs base="op" sticky label="Opportunities" value={tab} onChange={setTab}
        items={[{ id: "calls", label: "Open calls" }, { id: "invites", label: "Team invites" }, { id: "teams", label: "Your teams" }, { id: "mine", label: "You shared" }, { id: "share", label: "Share one" }]} />
      <TabPanel base="op" id={tab}>
        {tab === "calls" && <PagedList key="calls" label="Open calls" version={version} load={opportunities.list} keyOf={(o) => o.id}
          empty={<EmptyState glyph="chance" title="No open calls yet" text="Know a grant, a conference or a job that fits people here? Share it." actions={[{ label: "Share one", onClick: () => setTab("share") }]} />}>
          {(o) => <OpportunityCard o={o} onChange={changed} onTeam={() => setTab("teams")} />}</PagedList>}
        {tab === "invites" && <TeamInvites />}
        {tab === "teams" && <MyTeams onFind={() => setTab("calls")} />}
        {tab === "mine" && <PagedList key="mine" label="Calls you shared" version={version} load={opportunities.mine} keyOf={(o) => o.id}
          empty={<EmptyState glyph="chance" title="You have not shared a call" actions={[{ label: "Share one", onClick: () => setTab("share") }]} />}>
          {(o) => <OpportunityCard o={o} onChange={changed} onTeam={() => setTab("teams")} />}</PagedList>}
        {tab === "share" && <ShareOpportunity onDone={() => setTab("mine")} />}
      </TabPanel>
    </div>
  );
}
