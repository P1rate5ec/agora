"use client";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { VaultKeyPanel } from "@/components/vault/VaultKeyPanel";
import { VaultEntries } from "@/components/vault/VaultEntries";
import { SharedWithMe } from "@/components/vault/SharedWithMe";
import { featureBySlug } from "@/lib/features";
import type { Identity } from "@/lib/vault/crypto";
import "@/styles/vault.css";

export default function VaultPage() {
  const [identity, setIdentity] = useState<Identity | null>(null);
  // Notifications about something shared with me open /vault?tab=shared.
  const asked = useSearchParams()?.get("tab") === "shared" ? "shared" : "mine";
  const [chosen, setChosen] = useState<string | null>(null);
  const tab = chosen ?? asked;
  const f = featureBySlug("vault")!;
  return (
    <>
      <PageHeader title="Idea Vault" subtitle="Keep unpublished ideas and files private, with proof of when you had them." actions={<PreviewTag />} />
      <Notices items={[...(f.notices ?? []), "Encrypted on your device; not independently reviewed yet. Agora stores your vault locked and cannot reset your passphrase. This relies on this app being genuine: its code comes from Agora's servers each time you open it, and changed code could read what you unlock."]} />
      <VaultKeyPanel identity={identity} onIdentity={setIdentity} />
      {identity && (
        <div style={{ marginTop: 16 }}>
          <Tabs base="vault" label="Idea Vault" value={tab} onChange={setChosen} items={[{ id: "mine", label: "My entries" }, { id: "shared", label: "Shared with me" }]} />
          <TabPanel base="vault" id={tab}>
            {tab === "mine" ? <VaultEntries identity={identity} /> : <SharedWithMe identity={identity} />}
          </TabPanel>
        </div>
      )}
    </>
  );
}
