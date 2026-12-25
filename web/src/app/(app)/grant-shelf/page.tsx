"use client";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { VaultKeyPanel } from "@/components/vault/VaultKeyPanel";
import { Borrowed } from "@/components/grantshelf/Borrowed";
import { LoanRequests } from "@/components/grantshelf/LoanRequests";
import { MyShelf } from "@/components/grantshelf/MyShelf";
import { SearchShelf } from "@/components/grantshelf/SearchShelf";
import { grantshelf } from "@/lib/api/grantshelf";
import { useApi } from "@/lib/useApi";
import { myRegisteredKey } from "@/lib/vault/keyChange";
import type { Identity } from "@/lib/vault/crypto";
import "@/styles/vault.css";

const TABS = ["search", "borrowed", "shelf", "requests"];

export default function GrantShelfPage() {
  const [identity, setIdentity] = useState<Identity | null>(null);
  // Notifications open /grant-shelf?tab=requests (lender) or ?tab=borrowed (borrower).
  const asked = useSearchParams()?.get("tab") ?? "";
  const [chosen, setChosen] = useState<string | null>(null);
  const tab = chosen ?? (TABS.includes(asked) ? asked : "search");
  const waiting = useApi(async () => (await grantshelf.incoming()).filter((l) => l.state === "requested").length, [tab]);
  const key = useApi(async () => !!(await myRegisteredKey()).key, [identity?.publicKeyB64]);
  return (
    <>
      <PageHeader title="Grant Shelf" subtitle="Borrow real grant applications, funded or not, and lend your own." actions={<PreviewTag />} />
      <Notices items={["Encrypted on your device; not independently reviewed yet. Agora stores the texts locked. This relies on this app being genuine: its code comes from Agora's servers each time you open it."]} />
      <Tabs base="gshelf" label="Grant Shelf" value={tab} onChange={setChosen} items={[{ id: "search", label: "Search" }, { id: "borrowed", label: "Borrowed" }, { id: "shelf", label: "My shelf" },
        { id: "requests", label: "Requests", count: waiting.data }]} />
      <TabPanel base="gshelf" id={tab}>
        <div className="stack">
          {(tab !== "search" || key.data === false) && <VaultKeyPanel identity={identity} onIdentity={setIdentity} />}
          {tab === "search" && <SearchShelf hasKey={!!identity || key.data !== false} onAsked={() => setChosen("borrowed")} />}
          {tab === "borrowed" && <Borrowed identity={identity} />}
          {tab === "shelf" && <MyShelf identity={identity} />}
          {tab === "requests" && <LoanRequests identity={identity} />}
        </div>
      </TabPanel>
    </>
  );
}
