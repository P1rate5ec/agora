"use client";
import "@/styles/settle.css";
import Link from "next/link";
import { useParams } from "next/navigation";
import { surveys } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { AlreadyAnswered, TakeSurvey } from "@/components/surveys/TakeSurvey";
import { Skeleton, ErrorState } from "@/components/kit";

export default function TakeSurveyPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => surveys.take(id), [id]);
  return (
    <div className="fx">
      <div className="spread" style={{ marginBottom: 16 }}><Link href="/surveys">← Surveys</Link><PreviewTag /></div>
      {s.error?.includes("already answered") ? <AlreadyAnswered id={id} />
        : s.error ? <ErrorState message={s.error} onRetry={s.reload} />
        : s.loading || !s.data ? <Skeleton variant="field" count={3} label="Loading survey" />
        : (
          <>
            <PageHeader title={s.data.title} topBarTitle="Survey" showTitleOnPhone subtitle={`${s.data.sponsored ? "Sponsored by" : "By"} ${s.data.by}${s.data.description ? ` · ${s.data.description}` : ""}`}
              actions={s.data.label ? <span className="tag tag-accent">{s.data.label}</span> : undefined} />
            <TakeSurvey survey={s.data} />
          </>
        )}
    </div>
  );
}
