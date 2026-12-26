"use client";
// Staff: the queues of features that are switched on for this person (GET /v1/features, like every other screen).
// A feature that is off has no tab here, and the server answers 404 for it.
import { useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { QUEUE_MODULES, STAFF_JOBS, type QueueModule } from "@/lib/api/staffQueues";
import { isEnabled } from "@/lib/release";
import { useFeatures } from "@/lib/useFeatures";
import { EmptyState, ErrorState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { BusinessQueue, DeskQueue, FavorQueue, FolkloreQueue, ProamQueue, RecordQueue, SkillQueue, SurveyQueue, TickleQueue } from "./queues/CommunityQueues";
import { BudgetTool, JobQueue, JournalQueue, VerdictQueue, WorkspaceQueue } from "./queues/OperationsQueues";
import { PaymentQueues } from "./queues/PaymentQueues";
import { LabQueue } from "./queues/LabQueue";
import { OutsideEarQueue } from "./queues/OutsideEarQueue";
import { useStaffRole } from "./staffKit";
import { BotReview } from "./queues/BotReview";

interface Queue { module: QueueModule; label: string; admin?: boolean; view: (admin: boolean) => ReactNode }
const QUEUES: Queue[] = [
  { module: "business", label: "Business", view: (a) => <BusinessQueue admin={a} /> },
  { module: "surveys", label: "Surveys", view: () => <SurveyQueue /> },
  { module: "tickles", label: "Tickles", view: () => <TickleQueue /> },
  { module: "settleit", label: "Settle It", view: () => <RecordQueue /> },
  { module: "frontdesk", label: "Desks", view: () => <DeskQueue /> },
  { module: "folklore", label: "Folklore", view: () => <FolkloreQueue /> },
  { module: "favorloops", label: "Favors", view: () => <FavorQueue /> },
  { module: "proam", label: "Requests", view: () => <ProamQueue /> },
  { module: "outsideear", label: "Outside Ear", view: (a) => <OutsideEarQueue admin={a} /> },
  { module: "payments", label: "Payments", admin: true, view: () => <PaymentQueues /> },
  { module: "workspaces", label: "Servers", admin: true, view: () => <WorkspaceQueue /> },
  { module: "bots", label: "Bots", view: () => <BotReview /> },
  { module: "agents", label: "AI limits", admin: true, view: () => <BudgetTool /> },
  { module: "signedskills", label: "Skills", admin: true, view: () => <SkillQueue /> },
  { module: "publishing", label: "Journals", admin: true, view: () => <JournalQueue /> },
  { module: "ftlabs", label: "Labs", admin: true, view: () => <LabQueue /> },
  { module: "fieldverdict", label: "Verdicts", admin: true, view: () => <VerdictQueue /> },
];

export function FeatureQueues() {
  const features = useFeatures();
  const role = useStaffRole();
  const [picked, setPicked] = useState(useSearchParams()?.get("tab") ?? "");
  if (features.error && !features.data) return <ErrorState message="Could not see which features are on." onRetry={features.reload} />;
  if (!features.data || !role.ready) return <Skeleton variant="card" count={2} label="Loading feature queues" />;
  if (!role.staff) return <EmptyState glyph="private" title="Staff only" text="These queues are handled by Agora staff." />;
  const on = QUEUE_MODULES.filter((m) => isEnabled(features.data, m));
  const queues = QUEUES.filter((x) => (on as string[]).includes(x.module) && (role.admin || !x.admin));
  const jobs = STAFF_JOBS.some((j) => (on as string[]).includes(j.module) && (role.admin || j.role === "moderator"));
  const tabs = [...queues.map((x) => ({ id: x.module as string, label: x.label })), ...(jobs ? [{ id: "jobs", label: "Jobs" }] : [])];
  if (!tabs.length) return <EmptyState glyph="quiet" title="No feature queue" text="None of the features that need staff are switched on." />;
  const tab = tabs.some((t) => t.id === picked) ? picked : tabs[0]!.id;
  return (
    <>
      <Tabs base="fq" label="Feature" sticky items={tabs} value={tab} onChange={setPicked} />
      <TabPanel base="fq" id={tab} className="stack">
        {tab === "jobs" ? <JobQueue modules={on} admin={role.admin} /> : queues.find((x) => x.module === tab)?.view(role.admin)}
      </TabPanel>
    </>
  );
}
