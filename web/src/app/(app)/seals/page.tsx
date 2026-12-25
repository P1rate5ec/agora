"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit/Tabs";
import { PageHeader } from "@/components/ui";
import { CheckProof } from "@/components/seals/CheckProof";
import { NewSeal } from "@/components/seals/NewSeal";
import { MySeals, SharedSeals } from "@/components/seals/SealList";
import { seals } from "@/lib/api/seals";
import { useApi } from "@/lib/useApi";

export default function SealsPage() {
  const router = useRouter();
  const [tab, setTab] = useState("mine");
  const shared = useApi(() => seals.shared(), [], { key: ["seals", "shared"] });
  const waiting = shared.data?.filter((x) => x.can_approve).length ?? 0;
  return (
    <>
      <PageHeader title="Seals" subtitle="Show later that you had exactly this file, or this idea, at a certain time, without showing it to anyone now." actions={<PreviewTag />} showSubtitleOnPhone />
      <Tabs base="seals" label="Seals" value={tab} onChange={setTab} items={[{ id: "mine", label: "My seals" },
        { id: "shared", label: "For me", count: waiting || undefined }, { id: "new", label: "New" }, { id: "check", label: "Check a file" }]} />
      <TabPanel base="seals" id={tab}>
        {tab === "mine" && <MySeals onNew={() => setTab("new")} />}
        {tab === "shared" && <SharedSeals />}
        {tab === "new" && <NewSeal onDone={(x) => router.push(`/seals/${encodeURIComponent(x.seal_id)}`)} />}
        {tab === "check" && <CheckProof />}
      </TabPanel>
    </>
  );
}
