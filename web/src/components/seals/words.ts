import { formatDay } from "@/lib/format";
import type { SealView } from "@/lib/api/seals";

const list = (names: string[]) => (names.length < 2 ? names[0] ?? "" : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

/** The opening rule in one sentence, from the viewer's side. */
export function ruleText(x: SealView): string {
  const r = x.release_policy;
  if (!r) return "Only you can see this seal.";
  const from = r.not_before ? ` from ${formatDay(r.not_before)}` : "";
  const to = x.is_owner && x.recipients.length ? ` Then ${list(x.recipients.map((p) => p.name))} can open it.` : "";
  if (r.type === "inactivity") return `Opens if ${x.is_owner ? "you do" : `${x.owner_name} does`} not check in for ${r.inactive_days} days.${to}`;
  const names = x.approvers.map((p) => p.name);
  if (!names.length) return `Opens${from}.${to}`;
  const who = r.type === "k_of_n" && r.k && r.k < names.length ? `${r.k} of ${list(names)} approve` : `${list(names)} ${names.length === 1 ? "approves" : "approve"}`;
  return `Opens when ${who}${from && `, not before ${formatDay(r.not_before!)}`}.${to}`;
}

/** What happens next, or null when nothing does. */
export function nextText(x: SealView): string | null {
  if (x.released) return x.can_open ? "It is open. You can download the content now." : "It is open. The proof is available to the people named in the rule.";
  const r = x.release_policy;
  if (!r) return null;
  if (x.can_approve) return `${x.owner_name} asked you to approve opening this. It stays closed until the rule is met.`;
  if (r.type === "inactivity") return x.opens_after ? `Check in before ${formatDay(x.opens_after)}. You get a warning a week earlier.` : null;
  const gone = x.approvers.filter((p) => p.gone && !p.approved_at);
  if (gone.length && x.is_owner) return "Someone who has to approve left Agora. Choose another person, or this can never open.";
  const done = x.approvers.filter((p) => p.approved_at).length;
  const need = r.type === "k_of_n" ? r.k ?? x.approvers.length : x.approvers.length;
  if (done < need) return `Waiting for ${need - done} more ${need - done === 1 ? "approval" : "approvals"}.`;
  return r.not_before ? `It opens by itself on ${formatDay(r.not_before)}.` : null;
}

export function stampText(x: Pick<SealView, "timestamp">): string {
  const outside = Object.entries(x.timestamp.methods).filter(([m]) => m !== "local_chain");
  if (x.timestamp.sandbox) return "Agora's log, plus a test timestamp that proves nothing";
  if (outside.some(([, v]) => v === "complete")) return "Agora's log and an outside timestamp service";
  if (outside.length) return "Agora's log; an outside timestamp is on its way";
  return "Agora's log";
}
