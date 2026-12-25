"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { RecordsHome } from "@/components/humanhand/RecordsHome";
import { PageHeader } from "@/components/ui";
import { CAUTION } from "@/lib/api/humanhand";

export default function HumanHandPage() {
  const router = useRouter();
  return (
    <>
      <PageHeader title="Human Hand Record" subtitle="A record of what people did, and how AI was used, on a piece of work."
        actions={<div className="row"><PreviewTag /><Link className="btn btn-sm" href="/human-hand/verify">Check a record</Link></div>} />
      <Notices items={[CAUTION]} />
      <RecordsHome onCreated={(r) => router.push(`/human-hand/${encodeURIComponent(r.id)}`)} />
    </>
  );
}
