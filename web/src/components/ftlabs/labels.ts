// Plain words for everything the server names with a code. No code, id or JSON reaches a member from these screens.
import type { Engagement, EngagementStatus, JobStatus, Method, TrainingPlace, TrainingSpec } from "@/lib/api/ftlabs";

export const STATUS: Record<EngagementStatus, string> = {
  requested: "Asked", scoped: "Plan to agree", agreed: "Agreed", training: "Training", trained: "Ready to check", accepted: "Accepted",
  handed_over: "Handed over", declined: "Declined", cancelled: "Ended", failed: "Ended",
};
export const JOB_STATUS: Record<JobStatus, string> = {
  queued: "Waiting", running: "Training", succeeded: "Finished", failed: "Did not finish", cancelled: "Stopped", removed: "Removed",
};
export const PLACE: Record<TrainingPlace, string> = { group_workspace: "On our group's own workspace", agora_managed: "On Agora's training computer" };
export const METHOD: Record<Method, string> = { lora: "Light (LoRA)", qlora: "Light, less memory (QLoRA)", full: "Full" };
export const METHOD_HINT = "Light training adds a small part to the model. It is quicker, cheaper and enough for most goals. Full training changes the whole model.";
export const GPU: Record<string, string> = { "a100-80g": "NVIDIA A100, 80 GB", "h100-80g": "NVIDIA H100, 80 GB", l40s: "NVIDIA L40S" };
export const LICENCE: Record<string, string> = {
  "own-work": "Our own work", "cc-by-4.0": "CC BY 4.0 (free use with credit)", "cc-by-nc-4.0": "CC BY-NC 4.0 (no commercial use)",
  cc0: "CC0 (public domain)", mit: "MIT", "apache-2.0": "Apache 2.0", "proprietary-licensed": "Licensed to us by its owner", other: "Something else",
};
export const NEEDS_LICENCE_NOTE = ["proprietary-licensed", "other"];
export const SOURCE_STATUS = { active: "Permission given", needs_confirm: "Needs a new confirmation", withdrawn: "Withdrawn" } as const;
export const CURRENCIES = ["USD", "CAD", "EUR", "GBP"];

const HISTORY: Record<string, string> = {
  requested: "Asked the lab", plan_proposed: "Proposed a plan", plan_changed: "Proposed a new plan", agreed: "Agreed to the plan",
  source_added: "Registered data", source_confirmed: "Confirmed the permission for data", source_withdrawn: "Withdrew the permission for data",
  source_unconfirmed: "Data needs a new confirmation", file_stored: "Sent a data file", training_queued: "Started training",
  training_started: "Training began", training_stopped: "Training was stopped", training_done: "Training finished", training_failed: "Training did not finish",
  exam_linked: "Added an exam result, waiting for the other side", exam_link_refused: "Refused an exam result",
  exam_passed: "The model passed the exam", exam_failed: "The model did not pass the exam", accepted: "Accepted the model",
  accepted_manually: "Accepted the model after the group's own check", payment_separate: "Payment stays separate: both sides sign off on the deal itself",
  changes_requested: "Asked the lab for changes", handed_over: "Recorded the hand-over", ownership_registered: "Ownership was recorded",
  files_removed: "Removed the files", downloaded: "Downloaded a model file", dataset_card: "Updated the notes on the data",
  model_card: "Updated the notes on the model", declined: "Declined the request", cancelled: "Ended the project", failed: "Ended the project",
};
export const historyText = (kind: string) => HISTORY[kind] ?? "Updated the project";

export const STEPS = ["Ask", "Plan", "Data", "Train", "Check", "Hand over"] as const;
export const ENDED: EngagementStatus[] = ["declined", "cancelled", "failed"];

/** The step the project is at: index in STEPS, or its length when all steps are done. */
export function stepOf(e: Pick<Engagement, "status" | "sources" | "terms" | "history">): number {
  switch (e.status) {
    case "requested": case "scoped": return 1;
    case "agreed": return e.sources.some((s) => s.status === "active") ? 3 : 2;
    case "training": return 3;
    case "trained": return 4;
    case "accepted": return 5;
    case "handed_over": return STEPS.length;
    default: { // ended: how far it got
      const kinds = new Set(e.history.map((h) => h.kind));
      return kinds.has("accepted") || kinds.has("accepted_manually") ? 5 : kinds.has("training_done") ? 4 : kinds.has("training_queued") ? 3 : kinds.has("agreed") ? 2 : 1;
    }
  }
}

/** What happens next, for the person reading. */
/** The group asked for changes and no new model has come since. */
function changesOpen(e: Engagement): boolean {
  const last = (kind: string) => e.history.map((h) => h.kind).lastIndexOf(kind);
  return last("changes_requested") > last("training_done");
}

export function nextStep(e: Engagement): string {
  const c = e.you_can;
  const lab = e.lab_name, group = e.group_name;
  switch (e.status) {
    case "requested": return c.is_staff ? "Read the goal, then propose a plan." : `${lab} reads your goal and proposes a plan.`;
    case "scoped":
      if (c.agree) return "Read the plan below. If it is right, agree to it.";
      return c.is_staff ? `Waiting for ${group} to agree to the plan.` : "A group admin reads the plan and agrees to it.";
    case "agreed":
      if (!e.sources.some((s) => s.status === "active")) return c.is_member ? "Register the data the model should learn from." : `Waiting for ${group} to register its data.`;
      return c.train ? "The plan is agreed. You can start training." : `${lab} starts the training.`;
    case "training": return e.jobs.some((j) => j.stopping) ? "Training is being stopped. This takes a minute." : "Training is under way. You can close this page; we will notify you when it ends.";
    case "trained":
      if (changesOpen(e)) return c.is_staff ? `${group} asked for changes (see History). Train again or change the plan.` : `You asked for changes. ${lab} trains again or proposes a new plan. You can still accept the model as it is.`;
      if (e.acceptance.mode === "manual") return c.decide ? "Try the model, then accept it or ask for changes." : "The group checks the model.";
      if (e.ready_to_accept.length) return c.decide ? "The model passed the exam. Accept it or ask for changes." : "A group admin accepts the model or asks for changes.";
      if (e.evals.some((v) => v.can_answer)) return "Look at the exam result below and say whether it belongs to this model.";
      if (e.evals.some((v) => v.current && v.status === "waiting")) return "An exam result waits for the other side to confirm it.";
      return "Run the agreed exam on the model, then add the result.";
    case "accepted": return c.hand_over ? "Download the model and record that you received it." : "A group admin records the hand-over.";
    case "handed_over": return "All done. The model is yours.";
    case "declined": return `${lab} cannot take this on. You can ask another lab.`;
    default: return "This project has ended. Its files were removed.";
  }
}

export const percent = (x: number) => `${Math.round(x * 1000) / 10}%`;
export function hours(h: number): string {
  if (h < 0.02) return "under a minute";
  if (h < 1) return `about ${Math.max(1, Math.round(h * 60))} minutes`;
  if (h < 48) return `about ${h < 10 ? Math.round(h * 10) / 10 : Math.round(h)} hours`;
  return `about ${Math.round(h / 24)} days`;
}
export function size(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  if (bytes < 1e6) return `${Math.round(bytes / 1e3)} KB`;
  return bytes < 1e9 ? `${(bytes / 1e6).toFixed(1)} MB` : `${(bytes / 1e9).toFixed(1)} GB`;
}

export const DEFAULT_SPEC: TrainingSpec = {
  method: "lora", params_b: 7, train_tokens_m: 1, epochs: 3, learning_rate: 0.0002, batch_size: 8, max_seq_len: 1024, gpu: "a100-80g", gpus: 1,
  max_steps: 500, max_hours: 24, lora_rank: 16, lora_alpha: 32,
};
