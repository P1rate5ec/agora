"use client";
import { useCallback, useState } from "react";
import { houseExam } from "@/lib/api/houseExam";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { Compare } from "./Compare";
import { Models } from "./Models";
import { Questions } from "./Questions";
import { Runs } from "./Runs";
import { NextStep, nextStep, type ExamTab } from "./parts";
import { ReportContent } from "@/components/ReportContent";

/** One exam. `focusRun` comes from a notification ("your run is finished", "answers wait for marks"). */
export function ExamDetail({ id, focusRun }: { id: string; focusRun: string | null }) {
  const [closed, setClosed] = useState(false);  // deleted, or not a member (any more): trying again would not help
  const exam = useApi(() => houseExam.get(id).catch((x: unknown) => { setClosed(x instanceof ApiError && (x.status === 403 || x.status === 404)); throw x; }), [id]);
  const runs = useApi(() => houseExam.runs(id), [id]);
  const [chosen, setTab] = useState<ExamTab | null>(focusRun ? "runs" : null);
  const [focus, setFocus] = useState(focusRun);
  const { reload } = exam;
  const { reload: reloadRuns } = runs;
  const refresh = useCallback(() => reload(), [reload]);
  const x = exam.data;
  const step = x ? nextStep(x) : null;
  const tab = chosen ?? (x && x.runs.done >= 2 && step?.tab === "compare" ? "compare" : "questions");
  if (closed) {
    return (
      <>
        <PageHeader title="House Exam" back={{ href: "/house-exam", label: "House Exam" }} actions={<PreviewTag />} />
        <EmptyState k="private" title="You cannot open this exam" text="It was deleted, or it belongs to a group you are not in." actions={[{ label: "Your exams", href: "/house-exam" }]} />
      </>
    );
  }
  return (
    <>
      <PageHeader title={x?.title ?? "House Exam"} subtitle={x ? x.group_name : undefined} back={{ href: "/house-exam", label: "House Exam" }} showTitleOnPhone actions={<PreviewTag />} />
      <Async state={exam}>
        {(d) => (
          <>
            <NextStep action={step!.tab !== tab && <button type="button" className="btn btn-sm btn-primary" onClick={() => setTab(step!.tab)}>{step!.label}</button>}>{step!.text}</NextStep>
            <Tabs base="exam" label="Parts of the exam" value={tab} onChange={(t) => setTab(t as ExamTab)} items={[
              { id: "questions", label: "Questions", count: d.questions.draft }, { id: "runs", label: "Runs", count: d.runs.needs_grading }, { id: "compare", label: "Compare" }, { id: "models", label: "Models" }]} />
            <TabPanel base="exam" id={tab}>
              {tab === "questions" && <Questions exam={d} onChange={refresh} />}
              {tab === "runs" && <Runs exam={d} runs={runs} focus={focus} onChange={refresh} go={setTab} />}
              {tab === "compare" && <Compare exam={d} runs={runs} go={setTab} />}
              {tab === "models" && <Models exam={d} onChange={refresh} onUploaded={(rid) => { setFocus(rid); reloadRuns(); refresh(); setTab("runs"); }} />}
            </TabPanel>
            <div className="row"><ReportContent surface="houseexam:exam" id={d.id} what="this exam and its questions" /></div>
          </>
        )}
      </Async>
    </>
  );
}
