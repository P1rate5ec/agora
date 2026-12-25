"use client";
import { useParams } from "next/navigation";
import { account } from "@/lib/api";
import { publishing } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { ErrorState, Skeleton } from "@/components/kit";
import { JournalPage } from "@/components/publishing/JournalPage";
import "@/styles/publishing.css";

export default function OneJournalPage() {
  const { id } = useParams<{ id: string }>();
  const me = useApi(() => account.me(), []);
  const state = useApi(() => publishing.journal(id), [id]);
  const gone = /not found|not enabled/i.test(state.error ?? "");
  return (
    <>
      <PageHeader title={state.data?.name ?? "Journal"} topBarTitle="Journal" showTitleOnPhone back={{ href: "/publishing?tab=journals", label: "Journals" }} actions={<PreviewTag />} />
      {state.data ? <JournalPage j={state.data} meId={me.data?.user_id ?? ""} reload={state.reload} key={`${state.data.my_role}-${state.data.status}`} />
        : state.error ? <ErrorState message={gone ? "This journal does not exist or is not open to you." : state.error} onRetry={gone ? undefined : state.reload} />
        : <Skeleton variant="card" count={2} label="Loading journal" />}
    </>
  );
}
