"use client";
import { useCallback, useState, type ReactNode } from "react";
import type { ExamDetail, ExamRun, ItemKind, RunStatus } from "@/lib/api/houseExam";
import { StatusTag } from "@/components/ui";
import { toast } from "@/components/kit";

export const MIN_SHARED = 5;  // fewer questions never give a verdict (services stats.MIN_ITEMS)
export const KINDS: { value: ItemKind; label: string; hint: string }[] = [
  { value: "rubric", label: "Written answer", hint: "A person marks it, or AI if you allow it for a run." },
  { value: "numeric", label: "A number", hint: "Marked by rule: right when it is close enough to your number." },
  { value: "exact", label: "An exact word or value", hint: "Marked by rule: right when the last line matches." },
];
export const kindLabel = (k: string) => KINDS.find((x) => x.value === k)?.label ?? "Question";
export const pct = (x: number) => `${Math.round(x * 100)}%`;
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** The server's reasons come as half sentences ("the model did not answer"). */
export const sentence = (s: string) => `${s.charAt(0).toUpperCase()}${s.slice(1)}${/[.!?]$/.test(s) ? "" : "."}`;

const RUN_LABEL: Record<RunStatus, string> = { queued: "Waiting to start", running: "Running", needs_grading: "Needs your marks", done: "Finished", failed: "Stopped", cancelled: "Cancelled" };
export const isLive = (r: ExamRun) => r.status === "queued" || r.status === "running";
export function RunStatusTag({ run }: { run: ExamRun }) {
  return <StatusTag status={run.status} label={RUN_LABEL[run.status]} />;
}

/** One button press at a time: busy flag, a plain error in place, and a short confirmation. */
export function useAct() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const act = useCallback(async <T,>(work: () => Promise<T>, done?: string): Promise<T | undefined> => {
    setBusy(true);
    setErr(null);
    try {
      const out = await work();
      if (done) toast(done);
      return out;
    } catch (x) {
      setErr(x instanceof Error ? x.message : "That did not work. Please try again.");
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, err, act, setErr, error: err ? <p role="alert" className="alert alert-error">{err}</p> : null };
}

/** What happens next and whose turn it is. */
export function NextStep({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <section className="now-box ait-next" aria-label="What happens next"><p>{children}</p>{action}</section>;
}

/** The estimate as a dot, the range it could lie in as a band. The same numbers always stand beside it in words. */
export function RangeMark({ lo, hi, at, min, max, zero = false }: { lo: number; hi: number; at: number; min: number; max: number; zero?: boolean }) {
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - min) / (max - min || 1)) * 100))}%`;
  return (
    <div className="ait-range" aria-hidden="true">
      <i style={{ left: pos(lo), right: `calc(100% - ${pos(hi)})` }} />
      {zero && <u style={{ left: pos(0) }} />}
      <b style={{ left: pos(at) }} />
    </div>
  );
}

export function scoreText(r: ExamRun): string {
  if (r.score === null) return "No score yet";
  const [lo, hi] = r.ci;
  return `${pct(r.score)} right${lo !== null && hi !== null ? ` (likely between ${pct(lo)} and ${pct(hi)})` : ""}`;
}

export type ExamTab = "questions" | "runs" | "compare" | "models";
export function nextStep(x: ExamDetail): { text: string; tab: ExamTab; label: string } {
  const usable = x.models.filter((m) => m.approved && m.available);
  if (x.questions.draft > 0) return { text: `${plural(x.questions.draft, "draft question")} ${x.questions.draft === 1 ? "waits" : "wait"} for someone in the group to read and approve.`, tab: "questions", label: "Review drafts" };
  if (x.questions.approved === 0) return { text: "Start with questions from your own work that you know the answer to. A model can only be compared on questions you approved.", tab: "questions", label: "Add questions" };
  if (x.runs.needs_grading > 0) return { text: `${plural(x.runs.needs_grading, "run")} ${x.runs.needs_grading === 1 ? "has" : "have"} written answers that a person has to mark.`, tab: "runs", label: "Mark answers" };
  if (x.runs.open > 0) return { text: "A model is taking the exam now. You get a notification when it is done; you can leave this page.", tab: "runs", label: "See progress" };
  if (!usable.length) {
    return x.is_admin ? { text: "Choose which AI models may see your questions. Until then nothing leaves the group.", tab: "models", label: "Choose models" }
      : { text: "A group admin has to choose which AI models may see the questions before anyone can run the exam.", tab: "models", label: "See models" };
  }
  if (x.runs.done >= 2) return { text: "You have finished runs to compare. Compare the model you use now with a new one.", tab: "compare", label: "Compare" };
  if (x.questions.approved < MIN_SHARED) return { text: `You have ${plural(x.questions.approved, "approved question")}. A verdict needs at least ${MIN_SHARED}, and 20 or more give a clearer one.`, tab: "questions", label: "Add questions" };
  return { text: x.runs.done === 1 ? "One model has taken the exam. Run it with a second model to compare them." : "Ready. Let the model you use now take the exam first, then the new one.", tab: "runs", label: "Run the exam" };
}
