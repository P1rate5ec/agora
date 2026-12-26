// The words Governance uses for what the API stores (services/agora/modules/governance).
import type { DisputeKind, GovDispute, Proposal, Rules, Template } from "@/lib/api/governance";

export const TEMPLATES: { value: Template; label: string; hint: string }[] = [
  { value: "standard", label: "Simple majority", hint: "Half of the members vote and more say yes than no. Votes stay open for 3 days." },
  { value: "small_team", label: "Everyone agrees", hint: "For small teams: every member votes, and every vote is a yes. Votes stay open for 2 days." },
  { value: "open_community", label: "Two thirds", hint: "For large groups: a quarter of the members vote, and two thirds of them say yes. Votes stay open for a week." },
];
export const templateLabel = (t: unknown) => TEMPLATES.find((x) => x.value === t)?.label ?? "Your own rules";

const span = (hours: number) => (hours % 24 === 0 ? `${hours / 24} ${hours === 24 ? "day" : "days"}` : `${hours} hours`);
const share = (q: number) => (q >= 1 ? "Every member" : q === 0.5 ? "At least half of the members" : q === 0.25 ? "At least a quarter of the members"
  : `At least ${Math.round(q * 100)}% of the members`);
/** A charter's voting rules as label and sentence. */
export function describeRules(r: Rules): [string, string][] {
  const need = r.threshold === "unanimous" ? "Every member votes yes." : r.threshold === "two_thirds" ? "Two thirds of the yes and no votes are yes." : "More people vote yes than no.";
  return ([
    ["Who has to vote", `${share(r.quorum)}.`], ["It passes when", need], ["Votes stay open for", `${span(r.duration_hours)}, or until everybody has voted.`],
    ["New members", r.membership], ["Credit", r.credit], ["Money", r.money],
  ] as [string, string | undefined][]).filter((x): x is [string, string] => !!x[1]);
}

const ACTIONS: Record<string, string> = {
  custom: "Decision", change_charter: "Change of rules", admit_member: "New member", dispute_step1: "Dispute", spend_wallet: "Spending",
  upload_rules: "Upload rules", release_escrow: "Payment release", escrow_fund: "Payment for a deal",
};
export const actionLabel = (a: string) => ACTIONS[a] ?? "Group decision";

export function proposalStatus(p: Proposal): { label: string; tone: "turn" | "good" | "bad" | "quiet" } {
  if (p.status === "open") return p.my_vote ? { label: "You voted", tone: "quiet" } : { label: "Your vote is needed", tone: "turn" };
  if (p.status === "passed") return { label: "Passed", tone: "good" };
  if (p.status === "failed") return { label: "Did not pass", tone: "bad" };
  return { label: p.status === "no_quorum" ? "Too few votes" : "Withdrawn", tone: "quiet" };
}
/** What a passed vote did, when that is worth saying. */
export function effect(p: Proposal): string {
  const h = p.handler_result;
  if (p.status !== "passed" || !h) return "";
  if (h.error) return "The vote passed, but Agora could not carry it out. Ask an admin of the group to do it by hand.";
  if (h.invited) return "They were sent an invitation to accept.";
  if (h.admitted) return "They are now a member.";
  if (h.charter_version) return "The new rules are in force.";
  return "";
}

export const DISPUTE_KINDS: { value: DisputeKind; label: string }[] = [
  { value: "contribution", label: "Who did what" }, { value: "authorship", label: "Authorship" }, { value: "agreement", label: "An agreement" },
  { value: "conduct", label: "How someone behaved" }, { value: "other", label: "Something else" },
];
export const disputeKind = (k: string) => DISPUTE_KINDS.find((x) => x.value === k)?.label ?? "A dispute";

/** Where a dispute stands for this viewer, and whether it waits on them. */
export function disputeNow(d: GovDispute, me: string | undefined): { yours: boolean; title: string; text: string } {
  const party = !!me && d.parties.includes(me);
  if (d.status === "group_vote") return { yours: false, title: "The group is voting", text: "If the vote does not settle it, a volunteer from outside the group will help you find an answer." };
  if (d.status === "awaiting_mediator") return { yours: false, title: "Looking for a mediator", text: "We are looking for a volunteer who does not know anyone involved. You get an alert when somebody is found." };
  if (d.status === "mediation") {
    if (d.you_mediate && !d.resolution) return { yours: true, title: "Your turn: suggest a way out", text: "Talk to both sides, then write a proposal they can accept or refuse." };
    if (!d.resolution) return { yours: false, title: "The mediator is working on it", text: "They will write a proposal that each side can accept or refuse." };
    if (party && !d.responses[me]) return { yours: true, title: "Your turn: do you accept the proposal?", text: "It only counts if everyone involved accepts it." };
    return { yours: false, title: "Waiting for the others to answer", text: "It only counts if everyone involved accepts it." };
  }
  if (d.status === "resolved") return { yours: false, title: "Settled", text: d.outcome === "group_vote" ? "The group decided it by a vote." : "Everyone involved accepted the proposal." };
  if (d.status === "arbitration_referred") return { yours: false, title: "Needs somebody outside Agora", text: "The proposal was refused and money is involved. Agora does not decide such cases and holds no money." };
  return { yours: false, title: "Not settled", text: "Somebody refused the proposal. This is as far as Agora can take it." };
}
