"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { featureBySlug } from "@/lib/features";
import { PageHeader } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { BottomSheet, Page, Tabs, TabPanel } from "@/components/kit";
import { NewStudy } from "@/components/blindvalidation/NewStudy";
import { MyStudies, PublishedStudies } from "@/components/blindvalidation/StudyLists";

export default function BlindValidationPage() {
  const router = useRouter();
  const [tab, setTab] = useState("mine");
  const [creating, setCreating] = useState(false);
  return (
    <Page width="form">
      <PageHeader title="Blind Validation" subtitle="An independent lab checks your result without knowing what you predicted. The outcome is published, whatever it is."
        actions={<><PreviewTag /><button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>New study</button></>} />
      <Notices items={featureBySlug("blind-validation")?.notices} />
      <Tabs label="Blind Validation" base="bv" value={tab} onChange={setTab} items={[{ id: "mine", label: "My studies" }, { id: "published", label: "Published" }]} />
      <TabPanel base="bv" id={tab}>{tab === "mine" ? <MyStudies onNew={() => setCreating(true)} /> : <PublishedStudies />}</TabPanel>
      <BottomSheet open={creating} onClose={() => setCreating(false)} title="New study" size="full" width={600}>
        <NewStudy onCreated={(s) => router.push(`/blind-validation/${encodeURIComponent(s.id)}`)} />
      </BottomSheet>
    </Page>
  );
}
