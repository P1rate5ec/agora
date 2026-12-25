"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState } from "@/components/kit/States";
import { Select } from "@/components/kit/Select";
import { TabPanel, Tabs } from "@/components/kit/Tabs";
import { Async, PageHeader } from "@/components/ui";
import { AgreementRows, Agreements } from "@/components/ledger/Agreements";
import { CreditView } from "@/components/ledger/CreditView";
import { Work } from "@/components/ledger/Work";
import { groups } from "@/lib/api/groups";
import { ledger } from "@/lib/api/ledger";
import { useApi } from "@/lib/useApi";

function Screen() {
  const asked = useSearchParams()?.get("group") ?? "";
  const mine = useApi(() => groups.mine(), []);
  const signed = useApi(() => ledger.signedByMe(), []);
  const [picked, setPicked] = useState("");
  const [tab, setTab] = useState("work");
  const group = picked || mine.data?.find((g) => g.id === asked)?.id || mine.data?.[0]?.id || "";
  const old = signed.data?.filter((a) => a.former_member) ?? [];
  return (
    <>
      <PageHeader title="Contribution ledger" subtitle="Who did what, confirmed by the people who were there. And what you agreed on together." actions={<PreviewTag />} showSubtitleOnPhone />
      <Async state={mine} empty={(d) => !d.length} emptyState={<EmptyState glyph="group" title="You are not in a group yet" text="The ledger belongs to a group. Join one, or start one with the people you work with." actions={[{ label: "Find a group", href: "/groups" }]} />}>
        {(list) => (
          <div className="stack">
            <div className="field" style={{ maxWidth: 360 }}><label htmlFor="ledger-group">Group</label><Select id="ledger-group" value={group} onChange={setPicked} options={list.map((g) => ({ value: g.id, label: g.name }))} /></div>
            <Tabs base="ledger" label="Ledger" value={tab} onChange={setTab} items={[{ id: "work", label: "Work" }, { id: "credit", label: "Credit" }, { id: "agreements", label: "Agreements" }]} />
            <TabPanel base="ledger" id={tab} key={group}>
              {tab === "work" && <Work groupId={group} />}
              {tab === "credit" && <CreditView groupId={group} />}
              {tab === "agreements" && <Agreements groupId={group} />}
            </TabPanel>
          </div>
        )}
      </Async>
      {old.length > 0 && <section className="stack" style={{ marginTop: 32 }}><h2>Signed in groups you left</h2><AgreementRows list={old} h="h3" /></section>}
    </>
  );
}
export default function LedgerPage() {
  return <Suspense><Screen /></Suspense>;
}
