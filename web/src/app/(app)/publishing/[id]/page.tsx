"use client";
import { useParams } from "next/navigation";
import { useCallback } from "react";
import { publishing, type Manuscript } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { ErrorState, Skeleton } from "@/components/kit";
import { Workspace } from "@/components/publishing/Workspace";
import "@/styles/publishing.css";

export default function ManuscriptPage() {
  const { id } = useParams<{ id: string }>();
  const state = useApi(() => publishing.get(id), [id]);
  const { setData, reload } = state;
  const onChange = useCallback((m?: Manuscript) => (m ? setData(m) : reload()), [setData, reload]);
  const gone = state.error?.toLowerCase().includes("not found");
  return (
    <>
      <PageHeader title={state.data?.title ?? "Manuscript"} topBarTitle="Manuscript" showTitleOnPhone back={{ href: "/publishing", label: "Publishing" }} actions={<PreviewTag />} />
      {state.data ? <Workspace m={state.data} onChange={onChange} />
        : state.error ? <ErrorState message={gone ? "This manuscript does not exist, or you are neither in its group nor one of its authors." : state.error} onRetry={gone ? undefined : reload} />
        : <Skeleton variant="card" count={3} label="Loading manuscript" />}
    </>
  );
}
