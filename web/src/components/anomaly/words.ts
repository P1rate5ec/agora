/** Plain words for the drawer's facts and states. No API code is ever shown to a member. */
import type { AnomalyDirection, AnomalyEntry, AnomalyMatch, SameFact } from "@/lib/api/anomaly";
import { formatDay } from "@/lib/format";
import type { AnomalyFacts } from "@/lib/anomaly/signature";

export const DIRECTIONS: Record<AnomalyDirection, string> = {
  up: "Higher, or more than expected",
  down: "Lower, or less than expected",
  appeared: "Something showed up that should not be there",
  missing: "Something expected did not show up",
  flat: "Nothing changed, but it should have",
  shifted: "It moved: another place, time or color",
  unstable: "It kept changing for no reason",
  other: "Something else",
};
export const directionLabel = (d: string | null) => DIRECTIONS[(d ?? "other") as AnomalyDirection] ?? DIRECTIONS.other;

export const FACT_LABELS: Record<keyof AnomalyFacts, string> = {
  system: "What you studied",
  method: "How you measured it",
  quantity: "What you measured",
  direction: "Which way it went",
  expected: "What you expected",
  observed: "What you saw",
  magnitude: "How big the surprise was",
  conditions: "The conditions",
  other_names: "Other names for it",
};

export const SAME_LABELS: Record<SameFact, string> = {
  system: "What was studied",
  quantity: "What was measured",
  direction: "Which way the result went",
  method: "How it was measured",
  conditions: "The conditions",
  size: "How big the surprise was",
};

export const COMPARING: Record<NonNullable<AnomalyEntry["comparing"]>, string> = {
  off: "Not compared",
  outdated: "Needs saving again",
  waiting: "Comparing starts soon",
  on: "Being compared",
};

export const MATCH_STATUS: Record<AnomalyMatch["status"], string> = {
  pending: "Waiting",
  declined: "You said no",
  introduced: "Introduced",
  connected: "Names shared",
  closed: "Ended",
};
/** The match needs an answer from this member. */
export const needsMe = (m: AnomalyMatch) => m.status === "pending" && m.my_consent === null;
export const matchStatus = (m: AnomalyMatch) => (needsMe(m) ? "Needs your answer" : MATCH_STATUS[m.status]);

export const entryTitle = (e: AnomalyEntry) => e.label || e.system || "Untitled result";
export const penName = (m: AnomalyMatch) => m.introduction?.persona?.pen_name || "A member without a pen name";
/** A calendar date; "2026-12-05" is that day everywhere, not the evening before. */
export const day = (v: string) => formatDay(/^\d{4}-\d\d-\d\d$/.test(v) ? new Date(`${v}T12:00:00`) : v);
export const errText = (e: unknown, fallback = "That did not work. Please try again.") => (e instanceof Error && e.message ? e.message : fallback);
