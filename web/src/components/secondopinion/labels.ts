import type { Escalation, EscalationState } from "@/lib/api/secondopinion";

export const STATE_LABELS: Record<EscalationState, string> = {
  team: "Asking teammates", experts: "Asking experts", claimed: "Being answered", answered: "Answer ready",
  accepted: "Accepted", rejected: "Refused", expired: "No one was available", cancelled: "Cancelled", closed: "Closed",
};

/** The same states, said to the person who answers. */
export const HELPER_LABELS: Partial<Record<EscalationState, string>> = {
  claimed: "You are answering", answered: "You answered", accepted: "Your answer was accepted", rejected: "They kept looking",
};

/** What to call a question whose text this member may not see (any more). Never empty: it is also the link. */
export function questionText(e: Escalation): string {
  return e.question || e.teaser || (e.state === "cancelled" ? "A question that was cancelled" : "A question you were asked");
}

export function endedText(why: string | null | undefined): string {
  if (why === "everyone_declined") return "Everyone we asked passed on it.";
  if (why === "no_one_claimed") return "No one took it in time.";
  if (why === "deadline") return "Your time limit ran out.";
  return "There was no teammate or verified expert we could ask.";
}

const ORDER: EscalationState[] = ["team", "experts", "claimed", "answered", "accepted"];
/** The steps of a question, with where it is now. */
export function timeline(esc: Escalation): { label: string; status: "done" | "now" | "next" | "skipped" }[] {
  const at = esc.state === "rejected" ? 4 : ORDER.indexOf(esc.state);
  const steps = ["Teammates", "Verified experts", "Writing an answer", "Your decision", "Done"];
  const skipped = esc.claimed_step === "team" ? 1 : -1;
  return steps.map((label, i) => ({
    label, status: i === skipped ? "skipped" : i < at || (i === at && at === 4) ? "done" : i === at ? "now" : "next",
  }));
}

export const HISTORY: Record<string, string> = {
  escalated: "You asked", step_team: "Sent to teammates", step_experts: "Sent to verified experts", claimed: "Someone took it",
  declined: "Someone passed", released: "Given back", no_show: "No answer in time, sent out again", answered: "Answer received",
  accepted: "Accepted", rejected: "Refused", rated: "Rated", cancelled: "Cancelled", expired: "Ended without an answer",
  reported: "You reported it", spend_approved: "Payment approved",
};
