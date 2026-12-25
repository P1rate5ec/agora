import type { Story, StoryStatus } from "@/lib/api/makingof";

export const STATUS_LABEL: Record<StoryStatus, string> = {
  draft: "Draft", approved: "Approved", published: "Published", private: "Kept private", retracted: "Taken down",
};

export const AI_NOTE: Record<Story["ai_note"], string> = {
  "": "",
  group_no_ai: "This group does not allow AI, so the lines below are the plain record in date order.",
  no_opt_in: "Your AI features are off, so the lines below are the plain record in date order.",
  ai_unavailable: "The AI could not write this time, so the lines below are the plain record in date order.",
};

function names(list: string[]): string {
  return list.length <= 1 ? list[0] ?? "" : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`;
}

/** Whose turn it is and what happens next, in one sentence. */
export function nextStep(s: Story): string {
  if (s.status === "published") return "Published. Anyone named in it can take it down again.";
  if (s.status === "private") return "Kept private. Nothing was posted. It can be reopened.";
  if (s.status === "retracted") return "Taken down from the feed. It can be reopened, changed and approved again.";
  if (s.status === "approved") return s.can.publish ? "Everyone approved these exact words. You can publish them now." : "Everyone approved. Someone named in the story can publish it.";
  const waiting = s.people.filter((p) => !p.approved);
  if (!waiting.length) return "Waiting for approval.";
  const who = names(waiting.map((p) => (p.me ? "you" : p.name)));
  const first = `Waiting for ${who} to approve.`;
  return waiting.some((p) => p.declined) ? `${first} Someone said no: change the words and ask again.` : first;
}
