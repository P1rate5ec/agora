"use client";
import { useRouter } from "next/navigation";
import { handover, type Handover } from "@/lib/api/handover";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { Skeleton, ErrorState } from "@/components/kit";
import { Interview } from "./Interview";
import { HandoverDocument } from "./Document";
import { ReportContent } from "@/components/ReportContent";

const HOME = "/unfinished-business";

/** One handover: the questions, then the document. */
export function HandoverPage({ id }: { id: string }) {
  const router = useRouter();
  const state = useApi(() => handover.get(id), [id]);
  const set = (h: Handover) => state.setData(h);
  const h = state.data;
  return (
    <>
      <PageHeader title={h ? h.title : "Handover"} topBarTitle="Handover" showTitleOnPhone back={{ href: HOME, label: "Unfinished Business" }} />
      {state.error ? <ErrorState message={state.error} onRetry={state.reload} />
        : !h ? <Skeleton variant="row" count={3} label="Loading the handover" />
        : (
          <div className="stack">
            <Interview h={h} onChange={set} />
            <HandoverDocument h={h} onChange={set} onDeleted={() => router.push(HOME)} />
            <div><ReportContent surface="handover:document" id={h.id} what="this handover" /></div>
          </div>
        )}
    </>
  );
}
