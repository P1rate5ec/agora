/** Plain words for the states, warnings and history of a deposit. */
import { formatDay } from "@/lib/format";
import type { Deposit, DepositSummary, Role } from "@/lib/api/ifwevanish";

export const DAY = 86_400_000;
export const day = (iso: string | null | undefined) => (iso ? formatDay(iso) : "");
export const daysLeft = (iso: string, now = Date.now()) => Math.ceil((Date.parse(iso) - now) / DAY);
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export function inDays(iso: string, now = Date.now()): string {
  const n = daysLeft(iso, now);
  return n > 1 ? `in ${n} days` : n === 1 ? "by tomorrow" : n === 0 ? "today" : `${plural(-n, "day")} ago`;
}

export const STATE: Record<Deposit["state"], string> = {
  active: "Closed and watched", release_pending: "Release process started", releasable: "Agents are deciding", released: "Released", cancelled: "Cancelled",
};
export const ROLE: Record<Role, string> = {
  company: "You manage it", member: "Your group's", agent: "You are a release agent", arbiter: "You are the arbiter", beneficiary: "You would receive it",
};

export function summaryLine(d: DepositSummary): string {
  if (d.state === "active" && d.cancel_at) return `Will be cancelled on ${day(d.cancel_at)}`;
  if (d.state === "active" && d.next_due_at) return `Next check-in due ${day(d.next_due_at)} (${inDays(d.next_due_at)})`;
  if (d.state === "release_pending" && d.challenge_until) return `${d.depositor_name} can answer until ${day(d.challenge_until)}`;
  if (d.state === "releasable") return "The waiting period ended. The release agents decide now.";
  return "";
}

export function triggerWords(d: Deposit): string {
  const kind = d.trigger.kind;
  if (kind === "breach") return "The arbiter reported a breach of the agreement.";
  if (kind === "missed_heartbeat") return `${d.group_id ? `Nobody from ${d.depositor_name} checked in` : d.your_roles.includes("company") ? "You did not check in" : `${d.depositor_name} did not check in`} for ${d.heartbeat_days} days.`;
  return `Someone named on this deposit reported that ${d.depositor_name} is gone.`;
}

export function healthWords(d: Deposit): string[] {
  const h = d.health;
  const out: string[] = [];
  for (const r of h.reasons) {
    if (r === "too_few_agents") out.push(`Only ${h.agents_ready} of the ${h.agents_needed} release agents needed can act, so nothing could be released. Name more release agents.`);
    if (r === "no_recipients") out.push("Nobody is named to receive it, so nothing could be released. Add a recipient.");
    if (r === "no_spare_agent") out.push("There is no spare release agent: if one more drops out, nothing can be released.");
    if (r === "agent_unavailable") out.push("A release agent cannot act: their account is closed, or their vault key changed after you made the deposit.");
    if (r === "agents_not_accepted") out.push("Some release agents have not accepted yet. A short message to them helps.");
  }
  return out;
}

export function historyWords(h: NonNullable<Deposit["history"]>[number], names: Record<string, string>): string {
  const who = h.by === "deleted" ? "Someone who left Agora" : h.by ? names[h.by] ?? "Someone" : "";
  const whom = h.user_id ? names[h.user_id] ?? "someone" : "";
  const said: Record<string, string> = {
    deposited: `${who} made the deposit`, heartbeat: `${who} checked in`, new_version: `${who} uploaded a new version`,
    beneficiary_set: `${who} named ${whom} as a recipient`, licence_ended: `${who} removed ${whom} as a recipient`,
    agents_changed: `${who} changed the release agents`, settings_changed: `${who} changed the settings`,
    agent_accepted: `${who} accepted the part of release agent`, agent_left: `${who} stepped down as release agent`,
    arbiter_left: `${who} stepped down as arbiter`, beneficiary_left: `${who} no longer wants to receive it`,
    trigger: h.kind === "missed_heartbeat" ? "No check-in arrived in time: the release process started" : `${who} reported ${h.kind === "breach" ? "a breach" : "that the depositor is gone"}`,
    challenge_upheld: `${who} answered: the release process stopped`, challenge_window_closed: "The waiting period ended",
    breach_answered: `${who} answered the breach report`, breach_withdrawn: `${who} withdrew the breach report`, breach_lapsed: "The breach report lapsed",
    agent_approved: `${who} approved the release`, approval_withdrawn: `${who} took back their approval`, released: "Released to the recipients",
    received: `${who} opened the release`, cancel_requested: `${who} asked to cancel`, cancel_stopped: `${who} stopped the cancellation`, cancelled: "Cancelled",
    verified: "A test run confirmed the deposit works", verification_failed: "A test run of the deposit failed",
  };
  return said[h.action] ?? h.action.replace(/_/g, " ");
}
