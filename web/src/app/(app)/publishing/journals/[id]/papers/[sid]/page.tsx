"use client";
import { useParams } from "next/navigation";
import { publishing } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { DeskPage } from "@/components/publishing/DeskPage";
import "@/styles/publishing.css";

export default function EditorDeskPage() {
  const { id, sid } = useParams<{ id: string; sid: string }>();
  const state = useApi(() => publishing.desk(id, sid), [id, sid]);
  const recuse = /recuse/i.test(state.error ?? ""), closed = /not found|not enabled|board only/i.test(state.error ?? "");
  const back = { href: `/publishing/journals/${encodeURIComponent(id)}`, label: "Journal" };
  return (
    <>
      <PageHeader title={state.data?.paper.title ?? "Paper"} topBarTitle="Editor desk" showTitleOnPhone back={back} actions={<PreviewTag />} />
      {state.data ? <DeskPage d={state.data} reload={state.reload} key={state.data.status} />
        : recuse ? <EmptyState glyph="middle" title="Leave this one to your colleagues" text="You are too close to this paper to take part in the decision, so its reviews and checks stay hidden from you. Another editor will handle it." actions={[{ label: "Back to the journal", href: back.href }]} />
        : state.error ? <ErrorState message={closed ? "This page is only for the journal's board." : state.error} onRetry={closed ? undefined : state.reload} />
        : <Skeleton variant="card" count={2} label="Loading paper" />}
    </>
  );
}
