"use client";
import { useParams } from "next/navigation";
import { publishing } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { ErrorState, Skeleton } from "@/components/kit";
import { ReviewPage } from "@/components/publishing/ReviewPage";
import "@/styles/publishing.css";

export default function ReviewInvitationPage() {
  const { id } = useParams<{ id: string }>();
  const state = useApi(() => publishing.invitation(id), [id]);
  const gone = state.error?.toLowerCase().includes("not found");
  return (
    <>
      <PageHeader title={state.data?.manuscript_title ?? "Review"} topBarTitle="Review" showTitleOnPhone back={{ href: "/publishing?tab=reviews", label: "Reviews" }} actions={<PreviewTag />} />
      {state.data ? <ReviewPage inv={state.data} reload={state.reload} key={state.data.status} />
        : state.error ? <ErrorState message={gone ? "This invitation does not exist or is not for you." : state.error} onRetry={gone ? undefined : state.reload} />
        : <Skeleton variant="card" count={2} label="Loading review" />}
    </>
  );
}
