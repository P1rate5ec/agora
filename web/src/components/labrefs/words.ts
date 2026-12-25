import type { Answers, Evidence, LabStatus, Scale } from "@/lib/api/labrefs";

/** The ready-made questions, with what the ends of the scale mean. */
export const QUESTIONS: Record<Scale, { ask: string; low: string; high: string }> = {
  mentoring: { ask: "How good was the mentoring?", low: "Poor", high: "Excellent" },
  hours: { ask: "Were the expected hours sustainable?", low: "Not at all", high: "Yes" },
  authorship_fairness: { ask: "Was authorship decided fairly?", low: "Not at all", high: "Yes" },
  funding_stability: { ask: "Was the funding stable?", low: "Not at all", high: "Yes" },
};
export const AGAIN = "Would you join this lab again?";
export const AGAIN_WORDS: Record<NonNullable<Answers["would_join_again"]>, string> = { yes: "Yes", no: "No", unsure: "Not sure" };
export const EVIDENCE_WORDS: Record<Evidence, { label: string; hint: string }> = {
  coauthorship: { label: "A paper we wrote together", hint: "A publication imported through your ORCID sign-in that lists both you and the head of the lab." },
  orcid_employment: { label: "A job on my ORCID record", hint: "Added there by the institution itself, naming the lab. Entries you added yourself do not count." },
};
export const STATUS_WORDS: Record<LabStatus, string> = { former: "I worked there before", current: "I work there now" };
export const REPORT_REASONS = [
  { value: "harassment", label: "Harassment or threats" }, { value: "impersonation", label: "Someone is not who they seem" },
  { value: "scam", label: "They want to find out who I am" }, { value: "hate", label: "Hate" }, { value: "spam", label: "Spam" }, { value: "other", label: "Something else" },
];
