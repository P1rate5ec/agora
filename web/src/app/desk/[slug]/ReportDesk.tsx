"use client";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { ReportReasonForm } from "@/components/ReportReasonForm";
import { frontdesk } from "@/lib/api/frontdesk";
import { getServerSessionState, getSessionState, subscribeSession } from "@/lib/auth/session";

/** Report the page, or one published answer on it. Reports come from accounts only. */
export function ReportDesk({ slug, questionId, label }: { slug: string; questionId?: string; label: string }) {
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const [state, setState] = useState<"closed" | "open" | "sent">("closed");
  if (state === "sent") return <p role="status" className="small muted">Reported. Moderators will look at it.</p>;
  if (state === "open") {
    if (!session || expired) return <p className="small"><Link href="/signin">Sign in</Link> to report, or <Link href="/help">contact us</Link>.</p>;
    return <ReportReasonForm label={label} maxDetails={2000} onSend={(r, d) => frontdesk.reportPublic(slug, r, d, questionId)} onDone={() => setState("sent")} onCancel={() => setState("closed")} />;
  }
  return <button type="button" className="btn btn-sm btn-ghost" aria-label={label} onClick={() => setState("open")}>{questionId ? "Report" : label}</button>;
}
