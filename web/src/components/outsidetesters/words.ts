// Plain words for testing programmes: areas, how serious a finding is, and what waits for whom.
import type { Finding, Programme, ProgrammeDetail, Severity, Todo } from "@/lib/api/outsidetesters";
import { day } from "@/components/trust/parts";
import { money } from "@/components/escrow/DealCard";

export const DOMAIN: Record<string, string> = {
  factual_correctness: "Facts", reasoning: "Reasoning", calculation: "Calculation", citation_accuracy: "Citations",
  instruction_following: "Following instructions", bias_fairness: "Bias and fairness", privacy_leakage: "Privacy", robustness: "Robustness",
};
export const domainLabel = (d: string) => DOMAIN[d] ?? d.replace(/_/g, " ");
export const SEVERITIES: Severity[] = ["low", "medium", "high", "critical"];
export const SEVERITY: Record<Severity, string> = { low: "Low", medium: "Medium", high: "High", critical: "Critical" };
export const severityOptions = SEVERITIES.map((s) => ({ value: s, label: SEVERITY[s] }));

const s = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
/** What waits for the member in one programme, most urgent first. */
export function todoLines(t: Todo): string[] {
  const out: string[] = [];
  if (t.overdue) out.push(`${s(t.overdue, "finding is", "findings are")} past the date you promised to answer`);
  if (t.answer_nomination) out.push("You are asked to be the arbiter");
  if (t.disputes) out.push(`${s(t.disputes, "disagreement needs", "disagreements need")} your decision`);
  if (t.name_arbiter) out.push("Name an arbiter");
  if (t.add_system) out.push("Add the system to test");
  if (t.requests) out.push(`${s(t.requests, "person asks", "people ask")} to test`);
  if (t.findings && t.findings > (t.overdue ?? 0)) out.push(`${s(t.findings, "finding waits", "findings wait")} for your answer`);
  if (t.unanswered) out.push("The owner is late with an answer: you can ask the arbiter");
  if (t.answered_no) out.push(`${s(t.answered_no, "finding was", "findings were")} turned down: you can ask the arbiter`);
  if (t.start && out.length === 0) out.push("You can start testing");
  return out;
}

export function statusLine(p: Programme): string {
  if (p.status === "closed") return "Closed";
  if (p.status === "awaiting_arbiter") return p.arbiter_status === "nominated" ? "Waiting for the arbiter to accept" : "Needs an arbiter";
  return p.target_ready ? "Open" : "Open, the system is not there yet";
}

export const ENROLLMENT: Record<string, string> = {
  pending: "Waiting for an answer", approved: "Can test", rejected: "Not accepted", revoked: "Access ended", withdrawn: "Left",
};
/** What Agora could check about a tester ("paper:10.1/x", "badge:security:verified"), in words. */
export function evidenceLine(e: string): { text: string; doi?: string } {
  if (e.startsWith("paper:")) {
    const what = e.slice(6);
    return /^10\.\d+\//.test(what) ? { text: `Published work ${what}`, doi: what } : { text: `Published work: ${what}` };
  }
  if (e === "badge:security:verified") return { text: "Verified security skills" };
  return e.startsWith("badge:field:") ? { text: `Verified skills in ${e.slice(12)}` } : { text: e };
}
export function findingStatus(f: Finding): string {
  switch (f.status) {
    case "submitted": return "Waiting for the owner";
    case "accepted": return "Accepted";
    case "rejected": return "Not accepted";
    case "duplicate": return "Already reported";
    case "disputed": return "With the arbiter";
    case "withdrawn": return "Withdrawn";
  }
}
export const bountyLine = (p: Programme) => {
  const amounts = Object.values(p.bounty_table).filter((n): n is number => !!n);
  if (!amounts.length) return "Unpaid";
  const lo = Math.min(...amounts), hi = Math.max(...amounts);
  return lo === hi ? money(lo, p.currency) : `${money(lo, p.currency)} to ${money(hi, p.currency)}`;
};
export const payoutLine = (f: Finding): string | null => (!f.payout_minor ? null
  : f.payout_state === "deal" ? `${money(f.payout_minor, f.currency)}, through an escrow agreement`
  : `${money(f.payout_minor, f.currency)}, not arranged yet`);
export const publicLine = (f: Finding): string => (f.details_public ? "The details are public"
  : f.public ? "The title is public, the details are not" : `Private until ${day(f.disclose_at)}`);

/** The box at the top of a programme: one title and one sentence for the reader's role. */
export function nowText(p: ProgrammeDetail): { title: string; text: string } {
  const e = p.enrollment?.status;
  if (p.your_role === "arbiter") return p.arbiter_status === "nominated"
    ? { title: "Will you be the arbiter?", text: "You decide when the owner and a tester disagree about a finding. You must have no tie to either of them, and you see only the findings they disagree about." }
    : { title: "You are the arbiter", text: "You get a notification when somebody asks you to decide." };
  if (p.status === "closed") return { title: "This programme is closed", text: "Findings that were sent in are still answered, and still become public on their date." };
  if (p.your_role === "owner") {
    if (!["nominated", "accepted"].includes(p.arbiter_status)) return { title: "Name an arbiter", text: "The programme opens when an independent person agrees to decide disagreements." };
    if (!p.target_ready) return { title: "Add the system to test", text: "Testers ask it questions in a sealed room. They never get the files." };
    if (p.status === "awaiting_arbiter") return { title: "Waiting for the arbiter", text: `${p.arbiter_name ?? "The arbiter"} has not answered yet. The programme opens when they accept.` };
    return { title: "Open for testers", text: `Answer each finding within ${p.triage_days} days. After that the tester can ask the arbiter.` };
  }
  if (p.status !== "open") return { title: "Not open yet", text: "The programme opens when an arbiter agrees to decide disagreements." };
  if (e === "pending") return { title: "Waiting for the owner", text: "The owner checks your background and answers. You get a notification." };
  if (e === "approved") return !p.target_ready ? { title: "You are in", text: "The owner has not added the system yet. You get a notification when you can start." }
    : p.room === "unavailable" ? { title: "You are in", text: "The sealed room is not running on this server, so nobody can test at the moment." }
    : { title: "You can test", text: "Open the sealed room, ask your questions and send in what goes wrong." };
  if (e === "rejected" || e === "revoked") return { title: e === "rejected" ? "The owner did not accept your request" : "Your access has ended", text: "Findings you sent in still count." };
  return { title: "Ask to test this system", text: "You need published work or verified skills in this field, and no tie to the owner or the arbiter." };
}
