// The words the publishing screens use for the server's states, and whose turn it is.
import type { BadgeKind, BoardRole, DoiStatus, InvitationStatus, Manuscript, ManuscriptStatus, PolicyKey, Recommendation, SubmissionStatus, Target } from "@/lib/api/publishing";

export const STATUS: Record<ManuscriptStatus, string> = {
  draft: "Draft", ready: "Waiting for authors", preprint_posted: "Posted", under_review: "In review", reviewed: "Reviewed",
  accepted: "Accepted by a journal", published: "Published in a journal", withdrawn: "Withdrawn",
};
export const RECOMMENDATION: Record<Recommendation, string> = {
  accept: "Ready as it is", minor: "Small changes needed", major: "Large changes needed", reject: "Not convincing",
};
export const INVITATION: Record<InvitationStatus, string> = {
  invited: "Waiting for your answer", accepted: "You are reviewing", declined: "You said no", submitted: "Review sent",
  withdrawn: "Taken back by the authors", expired: "Ran out",
};
export const SUBMISSION: Record<SubmissionStatus, string> = {
  selected: "With the editors", revise: "Revision asked for", accepted: "Accepted", rejected: "Not accepted", published: "Published", withdrawn: "Withdrawn",
};
export const BADGE: Record<BadgeKind, { label: string; text: string }> = {
  peer_reviewed: { label: "Peer reviewed", text: "At least one signed or anonymous review is on record here." },
  replicated: { label: "Replicated", text: "Another team repeated the work and reported it on Agora." },
  open_data: { label: "Open data", text: "The data is public and openly licensed." },
  open_code: { label: "Open code", text: "The code is public and openly licensed." },
};
export const BOARD: Record<BoardRole, string> = { editor_in_chief: "Editor in chief", handling_editor: "Handling editor", board_member: "Board member" };
export const POLICY: Record<PolicyKey, { label: string; hint: string }> = {
  peer_review: { label: "Peer review", hint: "How many reviews a paper needs and who may write them." },
  ai_use: { label: "Use of AI", hint: "What authors, reviewers and editors must say about AI tools." },
  conflict_of_interest: { label: "Conflicts of interest", hint: "When editors and reviewers must step back." },
  corrections: { label: "Corrections and retractions", hint: "What happens when something published is wrong." },
  ethics: { label: "Ethics", hint: "Approvals needed for studies with people or animals, and how complaints are handled." },
};
export const TARGETS: { id: Target; name: string; text: string }[] = [
  { id: "zenodo", name: "Zenodo", text: "Agora sends it for you. All fields." },
  { id: "arxiv", name: "arXiv", text: "You upload it yourself; Agora prepares the files. Physics, maths, computing, statistics." },
  { id: "biorxiv", name: "bioRxiv", text: "You upload it yourself; Agora prepares the files. Biology." },
  { id: "medrxiv", name: "medRxiv", text: "You upload it yourself; Agora prepares the files. Health sciences." },
];
export const isUnwritten = (policy: string) => !policy.trim() || policy.startsWith("TODO");

export function doiWords(status: DoiStatus, isTest: boolean): string {
  if (isTest || status === "test") return "Test identifier, it leads nowhere";
  if (status === "pending") return "A DOI has been asked for";
  if (status === "submitted") return "DOI sent for registration; it can take a few days to work";
  if (status === "failed") return "The DOI could not be registered yet";
  return "No DOI";
}

export const STAGES = ["Write", "Authors agree", "Posted", "Review", "Revise"] as const;
/** Index of the current stage in STAGES; 5 = past them all. */
export function stageOf(m: Pick<Manuscript, "status" | "versions" | "doi">): number {
  const newest = m.versions.at(-1);
  switch (m.status) {
    case "draft": return 0;
    case "ready": return 1;
    case "preprint_posted": return newest?.doi || !newest ? 3 : 2;
    case "under_review": return 3;
    case "reviewed": return 4;
    default: return 5;
  }
}

const people = (names: string[]) => (names.length <= 2 ? names.join(" and ") : `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`);
const MISSING = { text: "write the text", abstract: "add a short abstract", authors: "list the authors" } as const;

/** One plain sentence or two: where the manuscript is, whose turn it is and what comes next. */
export function whatNow(m: Manuscript): string {
  const sending = m.deposits.some((d) => d.status === "sending");
  if (sending) return "It is being sent to the archive. This usually takes a minute; nothing can be changed meanwhile.";
  const mine = m.can.includes("confirm");
  const waiting = mine && m.waiting_for.length === 1 ? "you" : people(m.waiting_for);
  const newer = !!m.doi && !!m.versions.at(-1) && !m.versions.at(-1)!.doi;
  const update = newer ? (m.waiting_for.length ? ` The newest version is not posted yet: waiting for ${waiting} to confirm it.` : " The newest version is not posted yet; an author can post it.") : "";
  switch (m.status) {
    case "draft": return m.missing.length ? `Your group is writing. Before the authors can confirm it, ${m.missing.map((k) => MISSING[k]).join(", ")}.`
      : "Your group is writing. When the text is final, ask every author to confirm it.";
    case "ready": return m.waiting_for.length ? `Waiting for ${waiting} to confirm the text and the author list. Any change to the text starts this step again.`
      : "Every author has confirmed. An author can now post it in public.";
    case "preprint_posted": return `It is public. Next, invite people to review it in the open.${update}`;
    case "under_review": return `Reviewers are at work. When you have the reviews you need, close the round and revise.${update}`;
    case "reviewed": return `The reviews are in. Answer them, then write a revised version for a new round${m.journals_enabled ? ", or send the paper to a journal" : ""}.${update}`;
    case "accepted": return "A journal accepted this paper. Every author has to agree before it is published there.";
    case "published": return "This paper is published in a journal. Its text can no longer change here.";
    case "withdrawn": return "The authors withdrew this paper. The public record stays, marked as withdrawn, with the reason.";
  }
}
