/** A match in words for each side: status, next step, story. */
import { formatDay } from "@/lib/format";
import type { StepState } from "@/components/deals/parts";
import type { IdeaMatch } from "@/lib/api/ideamarket";

export const IDEA_STATUS: Record<string, string> = { private: "Private", sealed: "Open", matched: "Has a builder", withdrawn: "Withdrawn" };
export function matchStatus(m: IdeaMatch): string {
  const owner = m.role === "owner";
  switch (m.status) {
    case "invited": return "Invited";
    case "proposed": return owner ? "Wants to build" : "Waiting for an answer";
    case "accepted": return m.owner_signed || m.builder_signed ? "Half signed" : "Agreeing on terms";
    case "signed": return "Signed";
    case "declined": return owner ? "You said no" : "Declined";
    case "withdrawn": return owner ? "Builder stepped back" : "You stepped back";
    default: return "Ended";
  }
}
export const iSigned = (m: IdeaMatch) => (m.role === "owner" ? m.owner_signed : m.builder_signed);
export const isOpen = (m: IdeaMatch) => ["invited", "proposed", "accepted"].includes(m.status);
export const dealOver = (m: IdeaMatch) => ["closed", "released", "settled"].includes(m.deal_state ?? "");
export function myTurn(m: IdeaMatch): boolean {
  if (m.status === "invited") return m.role === "builder";
  if (m.status === "proposed") return m.role === "owner";
  if (m.status === "accepted") return !iSigned(m);
  return m.status === "signed" && m.role === "builder" && !!m.terms?.amount_minor && !!m.payments_available && (!m.deal_id || m.deal_state === "proposed" || m.deal_state === "accepted");
}

export function nextWords(m: IdeaMatch, other: string): { title: string; text: string } {
  const owner = m.role === "owner";
  const until = m.expires_at ? ` This stays open until ${formatDay(m.expires_at)}.` : "";
  switch (m.status) {
    case "invited": return owner ? { title: `Waiting for ${other}`, text: `You invited ${other} to look at your teaser and terms. They cannot see the sealed idea.${until}` }
      : { title: `${other} asks if you can build this`, text: `Read the teaser and the terms. If you are interested, say what you would bring. You do not see the sealed idea before both of you have signed.${until}` };
    case "proposed": return owner ? { title: `${other} wants to build this`, text: `Read what they would bring. If you say yes, you both read and sign the Idea Agreement. They see your idea only after that.${until}` }
      : { title: `Waiting for ${other}`, text: `The originator reads your offer and says yes or no. You can still suggest other terms.${until}` };
    case "accepted": return iSigned(m) ? { title: `Waiting for ${other} to sign`, text: `You have signed. The idea is opened to the builder when both signatures are there.${until}` }
      : { title: "Read the agreement and sign", text: `${(owner ? m.builder_signed : m.owner_signed) ? `${other} has already signed. ` : ""}Read the text below. If you want other terms, suggest them first: a change takes back every signature given so far.${until}` };
    case "signed": return owner ? { title: "Both of you have signed", text: `${other} can now read your full idea. Every time it is opened is recorded here.` }
      : { title: "Both of you have signed", text: "The full idea is open to you. Use it only for what you agreed, and keep it confidential." };
    case "declined": return { title: owner ? "You said no" : "Not this time", text: owner ? "They can offer again only if you change the teaser." : "The originator did not go on with this match. Nothing was signed." };
    case "withdrawn": return { title: owner ? "The builder stepped back" : "You stepped back", text: owner ? "Nothing was signed. Your idea is still sealed." : "Nothing was signed. You can offer again from the idea's page." };
    default: return { title: "This match has ended", text: "It ran out of time or the idea was withdrawn before both had signed. The idea stayed sealed." };
  }
}

export function matchSteps(m: IdeaMatch): { label: string; state: StepState }[] {
  const at = { invited: 0, proposed: 1, accepted: 2, signed: 3 }[m.status as string];
  const labels = ["Interest", "Originator says yes", "Both sign the agreement", "The idea is opened"];
  if (m.terms?.amount_minor) labels.push("One-off payment");
  if (at === undefined) return [{ label: matchStatus(m), state: "stopped" }];
  return labels.map((label, i) => {
    if (m.status === "signed") return { label, state: i < 4 ? "done" : dealOver(m) ? "done" : "now" };
    return { label, state: i < at ? "done" : i === at ? "now" : "ahead" };
  });
}

/** The overlap check's answers in words: {question: "yes"/"no"...} or any short text. */
export function overlapWords(overlap: unknown): string {
  const flat: string[] = [];
  const walk = (v: unknown) => {
    if (typeof v === "string") flat.push(v);
    else if (typeof v === "boolean") flat.push(v ? "yes" : "no");
    else if (Array.isArray(v)) v.forEach(walk);
    else if (v && typeof v === "object") Object.values(v).forEach(walk);
  };
  walk(overlap);
  const first = flat[0]?.trim().toLowerCase() ?? "";
  if (/^yes\b/.test(first)) return "Yes: the builder's own work already describes the same core idea.";
  if (/^no\b/.test(first)) return "No: the builder's own work does not describe the same core idea.";
  if (/^cannot/.test(first)) return "The check could not tell.";
  return flat[0] ? flat[0] : "The check gave no clear answer.";
}
