"use client";
import Link from "next/link";
import { Suspense, useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { PagedList, useTab } from "@/components/missingpiece/common";
import { PingSettings } from "@/components/missingpiece/PingSettings";
import { RequestCard } from "@/components/missingpiece/RequestCard";
import { missingpiece } from "@/lib/api/missingpiece";

const TABS = ["inbox", "mine", "board", "settings"] as const;

export default function MissingPiecePage() {
  return <Suspense fallback={<Skeleton variant="card" count={3} />}><Screen /></Suspense>;
}

function Screen() {
  const [tab, setTab] = useTab(TABS, "inbox");
  const [version, setVersion] = useState(0);
  const changed = () => setVersion((v) => v + 1);
  return (
    <div className="mp">
      <PageHeader title="Missing Piece" subtitle="Stuck on one thing? We ask the few people who may know. Never a crowd."
        actions={<><PreviewTag /><Link className="btn btn-primary" href="/missing-piece/new">Post a missing piece</Link></>} />
      <Tabs base="mp" sticky label="Missing Piece" value={tab} onChange={setTab}
        items={[{ id: "inbox", label: "Asked you" }, { id: "mine", label: "Yours" }, { id: "board", label: "Open board" }, { id: "settings", label: "Settings" }]} />
      <TabPanel base="mp" id={tab}>
        {tab === "inbox" && <PagedList key="inbox" label="Requests for you" version={version} load={missingpiece.inbox} keyOf={(r) => r.id}
          empty={<EmptyState glyph="lack" title="Nobody needs you right now" text="When someone's problem fits what you know, it shows up here. A good profile helps us ask you the right things."
            actions={[{ label: "See the open board", onClick: () => setTab("board") }, { label: "Edit your profile", href: "/profile/edit" }]} />}>
          {(r) => <RequestCard r={r} answers onChange={changed} />}</PagedList>}
        {tab === "mine" && <PagedList key="mine" label="Your requests" version={version} load={missingpiece.mine} keyOf={(r) => r.id}
          empty={<EmptyState glyph="lack" title="You have not asked for anything yet" text="Describe one thing you are stuck on. We find up to five people whose work fits and ask them for you."
            actions={[{ label: "Post a missing piece", href: "/missing-piece/new" }]} />}>
          {(r) => <RequestCard r={r} />}</PagedList>}
        {tab === "board" && <PagedList key="board" label="Open board" version={version} load={missingpiece.board} keyOf={(r) => r.id}
          empty={<EmptyState glyph="lack" title="The board is empty" text="Requests that anyone may answer show up here." />}>
          {(r) => <RequestCard r={r} answers onChange={changed} />}</PagedList>}
        {tab === "settings" && <PingSettings />}
      </TabPanel>
    </div>
  );
}
