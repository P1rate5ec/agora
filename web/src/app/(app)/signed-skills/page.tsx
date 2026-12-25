"use client";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { KeyPanel } from "@/components/skills/KeyPanel";
import { BrowseSkills, InstalledSkills, MySkills } from "@/components/skills/SkillLists";

const TABS = [{ id: "browse", label: "Browse" }, { id: "installed", label: "Installed" }, { id: "mine", label: "My skills" }, { id: "key", label: "Signing key" }];

export default function SignedSkillsPage() {
  const router = useRouter();
  const path = usePathname();
  const asked = useSearchParams()?.get("tab");
  const tab = TABS.some((t) => t.id === asked) ? asked! : "browse";
  return (
    <>
      <PageHeader title="Signed Skills" subtitle="Instructions for AI assistants, written and signed by verified experts."
        actions={<div className="row"><PreviewTag /><Link className="btn btn-primary btn-sm" href="/signed-skills/new">Write a skill</Link></div>} />
      <Tabs base="sk" label="Signed Skills" sticky items={TABS} value={tab} onChange={(t) => router.replace(t === "browse" ? path : `${path}?tab=${t}`, { scroll: false })} />
      <TabPanel base="sk" id={tab}>
        {tab === "browse" ? <BrowseSkills /> : tab === "installed" ? <InstalledSkills /> : tab === "mine" ? <MySkills /> : <KeyPanel />}
      </TabPanel>
    </>
  );
}
