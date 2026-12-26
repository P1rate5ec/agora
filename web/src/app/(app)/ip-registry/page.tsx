"use client";
import { useState } from "react";
import { account } from "@/lib/api/account";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit/Tabs";
import { Async, PageHeader } from "@/components/ui";
import { Browse, Mine } from "@/components/ipregistry/Lists";
import { NewItem } from "@/components/ipregistry/NewItem";
import { ipregistry } from "@/lib/api/ipregistry";
import { useApi } from "@/lib/useApi";

export default function IpRegistryPage() {
  const [tab, setTab] = useState("mine");
  const state = useApi(async () => { const [settings, me] = await Promise.all([ipregistry.settings(), account.me()]); return { settings, me }; }, []);
  return (
    <>
      <PageHeader title="IP registry" subtitle="A page for what you made: what it is, when it existed, who worked on it, and what others may do with it. It records claims; it does not decide who owns what." actions={<PreviewTag />} showSubtitleOnPhone />
      <Tabs base="ip" label="IP registry" value={tab} onChange={setTab} items={[{ id: "mine", label: "Mine" }, { id: "new", label: "Register" }, { id: "browse", label: "Browse" }]} />
      <TabPanel base="ip" id={tab}>
        <Async state={state}>{({ settings, me }) => <>
          {tab === "mine" && <Mine titlesOn={settings.titles_enabled} meId={me.user_id} onNew={() => setTab("new")} />}
          {tab === "new" && <NewItem settings={settings} me={me} />}
          {tab === "browse" && <Browse titlesOn={settings.titles_enabled} />}</>}</Async>
      </TabPanel>
    </>
  );
}
