"use client";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { proam } from "@/lib/api/proam";
import { useApi } from "@/lib/useApi";
import { isMissing } from "./common";
import { Browse } from "./Browse";
import { MyRequests } from "./MyRequests";
import { MyWork } from "./MyWork";
import { Profile } from "./Profile";

const TABS = [
  { id: "browse", label: "Find work" }, { id: "work", label: "My work" },
  { id: "requests", label: "My requests" }, { id: "profile", label: "My profile" },
];

export function ProAmScreen() {
  const asked = useSearchParams()?.get("tab") ?? "";  // notifications link straight to the tab that needs you
  const linked = TABS.some((t) => t.id === asked) ? asked : "";
  const [tab, setTab] = useState(linked || "browse");
  const [followed, setFollowed] = useState(linked);
  if (linked !== followed) {  // another notification opened while this screen is already up
    setFollowed(linked);
    if (linked) setTab(linked);
  }
  // null = no amateur profile yet, which is normal for a researcher.
  const profile = useApi(async () => {
    try {
      return await proam.profile();
    } catch (err) {
      if (isMissing(err)) return null;
      throw err;
    }
  }, []);
  return (
    <>
      <PageHeader title="Pro-Am Bridge" subtitle="Researchers ask for observations, builds and data. Skilled amateurs with equipment do them, for credit." actions={<PreviewTag />} />
      <Tabs base="proam" label="Pro-Am Bridge" sticky items={TABS} value={tab} onChange={setTab} />
      <TabPanel base="proam" id={tab} className="stack">
        {tab === "browse" && <Browse hasProfile={!!profile.data} toProfile={() => setTab("profile")} />}
        {tab === "work" && <MyWork />}
        {tab === "requests" && <MyRequests />}
        {tab === "profile" && <Profile state={profile} />}
      </TabPanel>
    </>
  );
}
