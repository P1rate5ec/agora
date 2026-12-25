"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { DealForm } from "@/components/escrow/DealForm";
import { DealList } from "@/components/escrow/DealList";
import { MyFees } from "@/components/escrow/Fees";
import { MediatorCases } from "@/components/escrow/MediatorCases";
import { featureBySlug } from "@/lib/features";

export default function EscrowPage() {
  const f = featureBySlug("escrow")!;
  const router = useRouter();
  const [open, setOpen] = useState(false);
  return (
    <>
      <PageHeader title="Deals" subtitle="Paid work with written terms: what is delivered, by when, for how much, and what happens if you disagree." actions={<><PreviewTag />{!open && <button className="btn btn-primary" onClick={() => setOpen(true)}>New deal</button>}</>} />
      <div className="esc-page">
        {open ? <DealForm onCreated={(d) => router.push(`/escrow/${encodeURIComponent(d.id)}`)} onCancel={() => setOpen(false)} />
          : <><MediatorCases /><DealList onNew={() => setOpen(true)} /><MyFees /></>}
        <Notices items={f.notices} />
      </div>
    </>
  );
}
