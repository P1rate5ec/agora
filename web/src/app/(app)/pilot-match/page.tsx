"use client";
import Link from "next/link";
import { Suspense } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { PagedList, useTab } from "@/components/missingpiece/common";
import { InviteCard } from "@/components/pilotmatch/LabInvite";
import { LabSettings, VerdictCard } from "@/components/pilotmatch/LabSettings";
import { PilotCard } from "@/components/pilotmatch/MakerPilot";
import { pilotmatch } from "@/lib/api/pilotmatch";

const TABS = ["invites", "tools", "verdicts", "labs"] as const;

export default function PilotMatchPage() {
  return <Suspense fallback={<Skeleton variant="card" count={3} />}><Screen /></Suspense>;
}

function Screen() {
  const [tab, setTab] = useTab(TABS, "invites");
  return (
    <div className="mp">
      <PageHeader title="Pilot Match" subtitle="Makers of research tools meet labs that want to try them, with the terms agreed first."
        actions={<><PreviewTag /><Link className="btn btn-primary" href="/pilot-match/new">Offer a tool</Link></>} />
      <Tabs base="pm" sticky label="Pilot Match" value={tab} onChange={setTab}
        items={[{ id: "invites", label: "For your groups" }, { id: "tools", label: "Your tools" }, { id: "verdicts", label: "Verdicts" }, { id: "labs", label: "Settings" }]} />
      <TabPanel base="pm" id={tab}>
        {tab === "invites" && <PagedList key="invites" label="Tools offered to your groups" load={pilotmatch.inbox} keyOf={(i) => i.invite_id}
          empty={<EmptyState glyph="trial" title="No tools to try yet" text="Turn on pilots for a group you run, and tools that fit its work show up here." actions={[{ label: "Turn on pilots", onClick: () => setTab("labs") }]} />}>
          {(i) => <InviteCard i={i} />}</PagedList>}
        {tab === "tools" && <PagedList key="tools" label="Your tools" load={pilotmatch.mine} keyOf={(p) => p.id}
          empty={<EmptyState glyph="trial" title="You have not offered a tool" text="Describe it once. We find groups that want pilots and work on something close." actions={[{ label: "Offer a tool", href: "/pilot-match/new" }]} />}>
          {(p) => <PilotCard p={p} />}</PagedList>}
        {tab === "verdicts" && <PagedList key="verdicts" label="Verdicts" load={pilotmatch.verdicts} keyOf={(v) => v.id}
          empty={<EmptyState glyph="judge" title="No verdicts yet" text="Labs can publish a short verdict when a pilot ends." />}>{(v) => <VerdictCard v={v} />}</PagedList>}
        {tab === "labs" && <LabSettings />}
      </TabPanel>
    </div>
  );
}
