"use client";
import { useParams } from "next/navigation";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { RecordView } from "@/components/humanhand/RecordView";
import { ErrorState, Skeleton } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { CAUTION, humanhand } from "@/lib/api/humanhand";
import { useApi } from "@/lib/useApi";

export default function HumanHandRecordPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => humanhand.get(id), [id]);
  return (
    <>
      <PageHeader title={s.data?.title ?? "Human Hand Record"} actions={<PreviewTag />} back={{ href: "/human-hand", label: "Records" }} showTitleOnPhone />
      <Notices items={[CAUTION]} />
      {s.error ? <ErrorState message={s.error} onRetry={s.reload} />
        : s.loading || !s.data ? <Skeleton variant="card" count={2} label="Loading record" />
        : <RecordView record={s.data} onChange={s.reload} />}
    </>
  );
}
