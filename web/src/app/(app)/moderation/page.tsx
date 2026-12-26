"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { moderation } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { Async, PageHeader } from "@/components/ui";
import { DeliveryProblems } from "@/components/staff/DeliveryProblems";
import { Appeals } from "@/components/staff/Appeals";
import { ModerationLog } from "@/components/staff/ModerationLog";
import { MemberTools } from "@/components/staff/MemberTools";
import { ReportCard } from "@/components/staff/ReportCard";
import { EvidenceHeld } from "@/components/staff/EvidenceHeld";
import { TabPanel, Tabs } from "@/components/kit";

const TABS = [{ id: "reports", label: "Reports" }, { id: "appeals", label: "Appeals" }, { id: "member", label: "Member" }, { id: "evidence", label: "Evidence" }, { id: "log", label: "Log" }];

const STEP_UP = "step_up" as const;

export default function ModerationPage() {
  // Links from other staff screens open a tab directly (/moderation?tab=member).
  const asked = useSearchParams()?.get("tab") ?? "";
  const [tab, setTab] = useState(TABS.some((t) => t.id === asked) ? asked : "reports");
  const q = useApi(async () => {
    try {
      return await moderation.queue();
    } catch (e) {
      if (needsStaffStepUp(e)) return STEP_UP;
      throw e;
    }
  });
  if (q.data === STEP_UP) {
    return (
      <>
        <PageHeader title="Moderation" subtitle="Every report from members, urgent ones first. Staff only; every action here is logged." />
        <StaffStepUp />
      </>
    );
  }
  const items = q.data;
  return (
    <>
      <PageHeader title="Moderation" subtitle="Every report from members, urgent ones first. Staff only; every action here is logged." />
      <Tabs items={TABS.map((t) => (t.id === "reports" && items ? { ...t, count: items.length, countTone: "neutral" as const } : t))}
        value={tab} onChange={setTab} label="Moderation" base="mod" sticky />
      {tab === "reports" && <TabPanel base="mod" id="reports">
        <p className="row"><Link className="btn btn-sm" href="/questions/review">Community review</Link></p>
        <DeliveryProblems />
        <Async state={{ ...q, data: items }} empty={(d) => d.length === 0}>
          {(list) => list.map((r) => (
            <ReportCard key={r.id} report={r} onDone={(updated) => q.setData(
              updated && updated.status === "awaiting_second"
                ? list.map((x) => (x.id === r.id ? { ...x, ...updated } : x))
                : list.filter((x) => x.id !== r.id))}
              onAssigned={(updated) => q.setData(list.map((x) => (x.id === r.id ? { ...x, ...updated } : x)))} />
          ))}
        </Async>
      </TabPanel>}
      {tab === "appeals" && <TabPanel base="mod" id="appeals"><Appeals /></TabPanel>}
      {tab === "member" && <TabPanel base="mod" id="member"><MemberTools /></TabPanel>}
      {tab === "evidence" && <TabPanel base="mod" id="evidence"><EvidenceHeld /></TabPanel>}
      {tab === "log" && <TabPanel base="mod" id="log"><ModerationLog /></TabPanel>}
    </>
  );
}
