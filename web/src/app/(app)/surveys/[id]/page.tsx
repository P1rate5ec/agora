"use client";
import "@/styles/settle.css";
import Link from "next/link";
import { useParams } from "next/navigation";
import { surveys } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { PreviewTag } from "@/components/FeatureScreen";
import { SurveyManage } from "@/components/surveys/SurveyManage";
import { Skeleton, ErrorState } from "@/components/kit";

export default function SurveyOwnerPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => surveys.get(id), [id]);
  return (
    <div className="fx">
      <div className="spread" style={{ marginBottom: 16 }}><Link href="/surveys">← Surveys</Link><PreviewTag /></div>
      {s.error ? <ErrorState message={s.error} onRetry={s.reload} />
        : s.loading || !s.data ? <Skeleton variant="card" count={2} label="Loading survey" />
        : <SurveyManage survey={s.data} onChange={s.setData} />}
    </div>
  );
}
