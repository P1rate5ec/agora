import type { Scope, StatementStatus } from "@/lib/api/folklore";

export const cap = (s: string) => (s ? s[0]!.toUpperCase() + s.slice(1) : s);
export const scopeLabel = (s: Scope) => `${cap(s.kind)}: ${s.name}`;

export const STATUS: Record<StatementStatus, { label: string; next: string }> = {
  pending: { label: "Being checked", next: "Other insiders are asked privately. The result is updated once a day." },
  visible: { label: "Visible", next: "Members can read it. Your name is never shown." },
  stale: { label: "Needs fresh confirmations", next: "It is hidden until enough insiders confirm it again." },
  hidden: { label: "Under review", next: "Readers reported it. A moderator decides whether it stays." },
  taken_down: { label: "Taken down", next: "A moderator removed it." },
  withdrawn: { label: "Withdrawn", next: "You withdrew it." },
  expired: { label: "Not confirmed", next: "Too few insiders confirmed it in time." },
};
