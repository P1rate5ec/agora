"use client";
// Shared by Second Opinion, Who Has This Data, Race Radar and Near-Miss, on top of the Missing Piece pieces.
import { useState, type ReactNode } from "react";
import { Avatar, CardTitle } from "@/components/kit";

export { errText, PersonLine, PersonLink, PlainText, useAct } from "@/components/missingpiece/common";

/** A part that opens, with the same + marker as "Why this post", so it does not look like plain text. */
export function Expander({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <details className="fy-why">
      <summary><span>{label}{hint && <span className="small muted"> · {hint}</span>}</span></summary>
      <div className="fy-why-body stack">{children}</div>
    </details>
  );
}

/** Title at the left, state at the right (above it on phones). */
export function CardHead({ title, status, as = "h2" }: { title: ReactNode; status?: ReactNode; as?: "h2" | "h3" }) {
  return <div className="mp-card-head"><CardTitle as={as}>{title}</CardTitle>{status}</div>;
}

/** A group: its square avatar, its name, and what it did. */
export function GroupLine({ name, children }: { name: ReactNode; children?: ReactNode }) {
  return (
    <div className="mp-person">
      <Avatar name={typeof name === "string" ? name : "?"} kind="group" size="sm" />
      <div className="mp-person-text"><strong>{name}</strong>{children && <span className="small muted">{children}</span>}</div>
    </div>
  );
}

/** State that starts from the address and follows it when a link changes it while the page is open. */
export function useFollowed<T>(wanted: T): [T, (v: T) => void] {
  const [seen, setSeen] = useState(wanted);
  const [value, setValue] = useState(wanted);
  if (wanted !== seen) {
    setSeen(wanted);
    setValue(wanted);
    return [wanted, setValue];
  }
  return [value, setValue];
}
