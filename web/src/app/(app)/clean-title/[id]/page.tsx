"use client";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { CheckForm } from "@/components/cleantitle/CheckForm";
import { ReportView } from "@/components/cleantitle/Report";
import { Async, PageHeader } from "@/components/ui";
import { cleantitle } from "@/lib/api/cleantitle";
import { useApi } from "@/lib/useApi";

export default function CleanTitleReportPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [again, setAgain] = useState(false);
  const state = useApi(() => cleantitle.report(id), [id]);
  return (
    <>
      <PageHeader title={state.data ? `Check of ${state.data.item_title}` : "Clean Title"} topBarTitle="Clean Title" back={{ href: "/clean-title", label: "Clean Title" }} />
      <Async state={state}>{(r) => (again ? <CheckForm again={r} onDone={(x) => { setAgain(false); router.push(`/clean-title/${encodeURIComponent(x.report_id)}`); }} /> : <ReportView r={r} onChange={state.setData} onAgain={() => setAgain(true)} />)}</Async>
    </>
  );
}
