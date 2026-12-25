"use client";
import { useParams } from "next/navigation";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { RecordView } from "@/components/humanhand/RecordView";
import { ErrorState, Skeleton } from "@/components/kit";
import { EmptyState, PageHeader } from "@/components/ui";
import { CAUTION, humanhand } from "@/lib/api/humanhand";
import { useApi } from "@/lib/useApi";

export default function HumanHandRecordPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => humanhand.get(id), [id]);
  return (
    <>
      <PageHeader title={s.data?.title ?? "Human Hand Record"} actions={<PreviewTag />} back={{ href: "/human-hand", label: "Records" }} showTitleOnPhone />
      <Notices items={[CAUTION]} />
      {s.error && /not found/i.test(s.error) ? <EmptyState k="empty" title="No record here" text="It was deleted, or you are not named in it. Ask the person who sent you the link." actions={[{ label: "Your records", href: "/human-hand" }]} />
        : s.error ? <ErrorState message={s.error} onRetry={s.reload} />
        : s.loading || !s.data ? <Skeleton variant="card" count={2} label="Loading record" />
        : <RecordView record={s.data} onChange={s.reload} />}
    </>
  );
}
