"use client";
import { useState, type ReactNode } from "react";
import { StateTag } from "@/components/kit";
import "@/styles/settle.css";
import type { Dispute, SettleStatus, Slot } from "@/lib/api/settleit";

/** The server's own sentence, starting with a capital. */
export const errorText = (e: unknown) => (e instanceof Error && e.message ? e.message.charAt(0).toUpperCase() + e.message.slice(1) : "Something went wrong");

export const STATUS_LABEL: Record<SettleStatus, string> = {
  invited: "Invitation sent", negotiating: "Agreeing the test", sealed: "Test sealed: choose who runs it",
  lab_pending: "Waiting for the runner", running: "Test running", resulted: "Result recorded",
  declined: "Declined", withdrawn: "Withdrawn", expired: "Lapsed without an answer", cancelled: "Cancelled",
};
export const CLOSED: SettleStatus[] = ["declined", "withdrawn", "expired", "cancelled"];

/** Who has to act, from this viewer's side, in one sentence. */
export function turnText(d: Dispute): string {
  const them = d.you === "A" ? d.names.B : d.names.A;
  if (CLOSED.includes(d.status)) return "This one is closed. Nothing more to do.";
  if (d.turn === "you") return "Your turn.";
  if (d.turn === "either") return "Either of you can take the next step.";
  if (d.turn === "runner") return `Waiting for ${d.names.runner ?? "the runner"}.`;
  if (d.turn === "other") return `Waiting for ${them}.`;
  return "Nothing is waiting on anyone.";
}

export function TurnBadge({ d }: { d: Dispute }) {
  return <StateTag tone={d.turn === "you" || d.turn === "either" ? "turn" : "quiet"}>{turnText(d).replace(/\.$/, "")}</StateTag>;
}

const STEPS = ["Invite", "Claims", "Agree the test", "Who runs it", "Result", "Both answer"];
export function stepIndex(d: Dispute): number {
  if (d.status === "invited") return 0;
  if (d.status === "negotiating") return d.page?.claims_and_predictions.A.submitted && d.page.claims_and_predictions.B.submitted ? 2 : 1;
  if (d.status === "sealed" || d.status === "lab_pending") return 3;
  if (d.status === "running") return 4;
  if (d.status === "resulted") return 5;
  return -1;
}

export function Stepper({ d }: { d: Dispute }) {
  const at = stepIndex(d);
  if (at < 0) return null;
  const done = d.status === "resulted" && d.page?.result?.standing !== "waiting";
  return (
    <ol className="stepper settle-stepper" aria-label={`Step ${at + 1} of ${STEPS.length}: ${STEPS[at]}`}>
      {STEPS.map((s, i) => (
        <li key={s} className={i < at || done ? "is-done" : i === at ? "is-on" : undefined} aria-current={i === at ? "step" : undefined}>
          <span className={i === at ? "settle-step-name" : "settle-step-name settle-step-quiet"}>{s}</span>
        </li>
      ))}
    </ol>
  );
}

/** Runs an API call, then `after`; shows the server's refusal in place. */
export function useAction(after: () => void) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      after();
      return true;
    } catch (e) {
      setErr(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  const problem: ReactNode = err ? <p role="alert" className="alert alert-error">{err}</p> : null;
  return { run, busy, problem };
}

export const nameOf = (d: Dispute, s: Slot | "?" | "runner") =>
  s === d.you ? "You" : s === "runner" ? d.names.runner ?? "The runner" : s === "?" ? "Someone" : d.names[s];
