"use client";
import type { GrantCard, LoanState, Part, Scope } from "@/lib/api/grantshelf";

export const PARTS: Part[] = ["full_text", "aims_page", "reviewer_summary"];
export const PART_LABELS: Record<Part, string> = { full_text: "Full application", aims_page: "Aims page", reviewer_summary: "Reviewers' comments" };
export const OUTCOMES: Record<string, string> = { funded: "Funded", not_funded: "Not funded" };
export const STATES: Record<LoanState, string> = {
  requested: "Waiting for an answer", active: "On loan", declined: "Declined", cancelled: "Taken back", returned: "Returned", revoked: "Ended by the lender", expired: "Time is up",
};
export const SCOPES: Record<Scope, string> = {
  everyone: "Any member with a profile", connections: "Only my connections", field: "Members in the same field", career_stage: "Members at a certain career stage",
};
export const STAGES: Record<string, string> = {
  undergrad: "Undergraduate", masters: "Master's student", phd: "PhD student", postdoc: "Postdoc", faculty: "Faculty", industry: "Industry", independent: "Independent", other: "Other",
};
export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
export const grantName = (g: Pick<GrantCard, "funder" | "scheme" | "year">) => `${g.funder} ${g.scheme} ${g.year}`;

export function GrantLine({ g }: { g: Omit<GrantCard, "lender" | "offers"> }) {
  return (
    <div>
      <div className="vault-row-title">{grantName(g)}</div>
      <div className="row small muted"><span>{g.field}</span><span>{OUTCOMES[g.outcome]}</span>{g.score_band && <span>Score: {g.score_band}</span>}</div>
    </div>
  );
}

/** A pen name with whatever has been checked about it; otherwise the neutral word. */
export function PenName({ who, fallback }: { who?: { pen_name: string | null; badges: unknown[] } | null; fallback: string }) {
  if (!who?.pen_name) return <>{fallback}</>;
  const badges = who.badges.filter((b): b is string => typeof b === "string").map((b) => b.replace(/_/g, " "));
  return <>{who.pen_name}{badges.length > 0 && <span className="muted"> ({badges.join(", ")})</span>}</>;
}
