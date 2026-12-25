"use client";
import "@/styles/settle.css";
import { useParams } from "next/navigation";
import { surveys } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { SurveyManage } from "@/components/surveys/SurveyManage";
import { Skeleton, ErrorState } from "@/components/kit";

export default function SurveyOwnerPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => surveys.get(id), [id]);
  return (
    <div className="fx">
      <PageHeader title={s.data?.audience === "group" ? "Your poll" : "Your survey"} back={{ href: "/surveys", label: "Surveys" }} actions={<PreviewTag />} />
      {s.error ? <ErrorState message={s.error} onRetry={s.reload} />
        : s.loading || !s.data ? <Skeleton variant="card" count={2} label="Loading survey" />
        : <SurveyManage survey={s.data} onChange={s.setData} />}
    </div>
  );
}
