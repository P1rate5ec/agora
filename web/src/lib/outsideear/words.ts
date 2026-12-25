import type { EarRequest } from "@/lib/api/outsideear";

export const REQUEST_STATUS: Record<EarRequest["status"], { label: string; text: string }> = {
  matching: { label: "Looking", text: "We are showing your question to up to three advisers at a time. We never tell you who, or how many said no." },
  matched: { label: "Answered", text: "An adviser took your question. The conversation is open." },
  no_match: { label: "Nobody found", text: "We could not find an adviser this time. You can ask again, or name fewer people if that is safe for you." },
  closed: { label: "Closed", text: "This question is closed. Its text is erased within a week." },
};
export const REPORT_REASONS = [
  { value: "harassment", label: "Harassment or threats" }, { value: "self_harm", label: "I am worried about this person's safety" },
  { value: "violence", label: "Danger to someone else" }, { value: "sexual", label: "Sexual content or advances" }, { value: "hate", label: "Hate" },
  { value: "impersonation", label: "Not who they say they are" }, { value: "scam", label: "Asking for money or favours" }, { value: "spam", label: "Spam" },
  { value: "other", label: "Something else" },
];
export const errText = (x: unknown) => {
  const m = x instanceof Error && x.message ? x.message : "Something went wrong. Try again.";
  return m === "not found" ? "This is no longer available." : m.charAt(0).toUpperCase() + m.slice(1);
};
/** The server sends days, not times. Shown as a day, never as "18 h ago", which would claim a time nobody gave. */
export const dayOf = (iso: string | null | undefined): string => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? new Date(+m[1]!, +m[2]! - 1, +m[3]!).toLocaleDateString("en", { month: "short", day: "numeric", year: "numeric" }) : "";
};
