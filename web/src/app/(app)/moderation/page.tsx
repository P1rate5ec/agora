"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { moderation } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import type { Report, ResolveAction } from "@/lib/api/moderation";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { Async, PageHeader, timeAgo } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { DeliveryProblems } from "@/components/staff/DeliveryProblems";
import { Appeals } from "@/components/staff/Appeals";
import { ModerationLog } from "@/components/staff/ModerationLog";
import { MemberTools } from "@/components/staff/MemberTools";
import { ReportedText } from "@/components/staff/ReportedText";
import { EvidenceHeld } from "@/components/staff/EvidenceHeld";
import { StaffAction } from "@/components/staff/staffKit";
import { staffSafety } from "@/lib/api/staffSafety";
import { TabPanel, Tabs } from "@/components/kit";

const TABS = [{ id: "reports", label: "Reports" }, { id: "appeals", label: "Appeals" }, { id: "member", label: "Member" }, { id: "evidence", label: "Evidence" }, { id: "log", label: "Log" }];

/** Kinds whose author the server cannot bind from the report itself (third-pass N11): a moderator names them. */
const UNBOUND_KINDS = new Set(["chat_message", "group", "other"]);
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
        <PageHeader title="Moderation queue" subtitle="Reports from chat, feed and profiles in one place. Moderators only." />
        <StaffStepUp />
      </>
    );
  }
  const items = q.data;
  return (
    <>
      <PageHeader title="Moderation queue" subtitle="Reports from chat, feed and profiles in one place. Moderators only." />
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

function ReportCard({ report: r, onDone, onAssigned }: {
  report: Report; onDone: (updated: Report | null) => void; onAssigned?: (updated: Report) => void;
}) {
  const needsAuthor = UNBOUND_KINDS.has(r.kind) && !r.target_user_id;
  const [author, setAuthor] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  const [noCopy, setNoCopy] = useState(false); // the evidence copy failed: offer removing without one

  async function resolve(action: ResolveAction, withoutCopy = false) {
    setError(null);
    const target = action !== "dismiss" && needsAuthor ? author.trim() : "";
    if (action !== "dismiss" && needsAuthor && !target) {
      setError("Name the author first: paste the member id of the person who wrote the reported message.");
      return;
    }
    try {
      onDone(withoutCopy ? await moderation.resolve(r.id, action, "", target || undefined, true)
        : await moderation.resolve(r.id, action, "", target || undefined));
    } catch (e) {
      if (action === "remove_content" && e instanceof ApiError && e.status === 409 && /could not be copied/.test(e.message)) setNoCopy(true);
      if (needsStaffStepUp(e)) setStepUp(true);
      else setError(e instanceof ApiError ? e.message : "Could not resolve this report. Try again.");
    }
  }

  async function take() {
    setError(null);
    try {
      onAssigned?.(await moderation.assign(r.id));
    } catch (e) {
      if (needsStaffStepUp(e)) setStepUp(true);
      else setError("Could not take this report. Try again.");
    }
  }

  return (
    <article className="card stack" aria-label={`Report ${r.id}`}>
      <div className="spread">
        <div className="row"><span className="tag">{r.kind}</span><strong>{r.reason}</strong><code className="small">{r.target_id}</code></div>
        <span className="small muted">{timeAgo(r.created_at)}</span>
      </div>
      {r.details && <p style={{ margin: 0 }}>{r.details}</p>}
      <ReportedText reportKind={r.kind} targetId={r.target_id} />
      {r.status === "awaiting_second" && (
        <p className="small" role="status" style={{ margin: 0 }}>
          {r.proposed_action === "ban" ? "Ban" : "Suspension"} proposed{r.proposed_by ? ` by ${r.proposed_by}` : ""}: another
          moderator (or an admin) must confirm it.
        </p>
      )}
      {needsAuthor && (
        <label className="stack small">
          <span>Author of the reported {r.kind === "chat_message" ? "message" : "content"} (member id). Needed for every
            action except dismiss: check the message in chat first.</span>
          <input className="input" value={author} onChange={(e) => setAuthor(e.target.value)} placeholder="member id"
            aria-label="Author of the reported content" />
          {r.claimed_user_id && (
            <span className="muted">The reporter named {r.claimed_user_id} (not verified; never acted on by itself).</span>
          )}
        </label>
      )}
      {stepUp && <StaffStepUp />}
      {error && <p role="alert" className="alert alert-error" style={{ margin: 0 }}>{error}</p>}
      {r.assigned_to && <p className="small muted" style={{ margin: 0 }}>Taken by <code>{r.assigned_to}</code></p>}
      {noCopy && (
        <div className="row"><ConfirmButton label="Remove without a copy" yesLabel="Remove" question="Remove it now and keep no evidence of the content?"
          onConfirm={() => resolve("remove_content", true)} /></div>
      )}
      <div className="row">
        {!r.assigned_to && <button className="btn btn-sm btn-ghost" onClick={() => void take()}>Take it</button>}
        <button className="btn btn-sm" onClick={() => resolve("dismiss")}>Dismiss</button>
        <button className="btn btn-sm" onClick={() => resolve("warn")}>Warn</button>
        <button className="btn btn-sm" onClick={() => resolve("remove_content")}>Remove content</button>
        <button className="btn btn-sm" onClick={() => resolve("suspend")}>
          {r.status === "awaiting_second" && r.proposed_action === "suspend" ? "Confirm suspension" : "Suspend"}</button>
        <ConfirmButton label={r.status === "awaiting_second" && r.proposed_action === "ban" ? "Confirm ban" : "Ban"}
          yesLabel="Ban" question="Ban this account on Agora, chat and feed?" onConfirm={() => resolve("ban")} />
        {r.source !== "staff" && (
          <StaffAction label="Keep a copy" title="Keep a copy as evidence?" confirm="Keep it" reason maxReason={500}
            effect={<p>For something serious the reporter did not mark that way. An encrypted copy is kept for a limited time, even if the content or the account is deleted. Only an admin can open it.</p>}
            run={async (v) => { await staffSafety.keepCopy(r.id, v.reason!); return "A copy is kept."; }} />
        )}
      </div>
    </article>
  );
}
