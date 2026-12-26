"use client";
import { useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { CREDITS, EQUIPMENT, KINDS, fieldOrder, proam, type DataField, type ProamRequestView } from "@/lib/api/proam";
import { money } from "@/components/escrow/DealCard";
import { formatDay } from "@/lib/format";
import { ReportContent } from "@/components/ReportContent";

export const message = (err: unknown): string => (err instanceof Error ? err.message : "Something went wrong");

export const isMissing = (err: unknown): boolean => err instanceof ApiError && err.status === 404;
export const words = (list: string) => list.split(",").map((x) => x.trim()).filter(Boolean);
/** A calendar day picked in the form counts until the end of that day. */
export const endOfDay = (day: string) => new Date(`${day}T23:59:00`).toISOString();

export function creditPromise(r: { credit_type?: string; pay_amount_minor?: number | null; currency?: string; credit_group_name?: string | null }): string {
  switch (r.credit_type) {
    case "co_authorship": return "Co-authorship. The researcher promises it; Agora records it in their group's contribution ledger but cannot enforce it.";
    case "assists": return "An Assist: a signed thank-you that shows on your profile once you accept it.";
    case "paid": return `${money(r.pay_amount_minor ?? 0, r.currency ?? "USD")} in test money. A draft only: no real money is charged or paid.`;
    default: return "Acknowledgement, listed on your record when your work is accepted.";
  }
}

/** Runs one action at a time and shows why it failed. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (err) {
      setError(message(err));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

export function Problem({ error }: { error: string | null }) {
  return error ? <p role="alert" className="alert alert-error">{error}</p> : null;
}

export function Field({ id, label, hint, children }: { id: string; label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}
    </div>
  );
}

function describeField(f: DataField): string {
  const range = f.min !== undefined || f.max !== undefined ? ` from ${f.min ?? "any"} to ${f.max ?? "any"}` : "";
  const base = f.type === "enum" ? `one of: ${(f.values ?? []).join(", ")}`
    : f.type === "boolean" ? "yes or no" : f.type === "integer" ? `a whole number${range}` : f.type === "number" ? `a number${range}` : "text";
  return `${base}${f.unit ? ` (${f.unit})` : ""}${f.required === false ? ", optional" : ""}`;
}

/** Everything someone needs before offering: what to do, what to send back, what they get. */
export function RequestFacts({ r }: { r: ProamRequestView }) {
  return (
    <div className="stack">
      <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{r.specs}</p>
      {r.safety_notes && <p className="notice" role="note">Safety: {r.safety_notes}</p>}
      <div>
        <strong>What to send</strong>
        <ul>{fieldOrder(r.data_format).map((n) => <li key={n}>{n}: {describeField(r.data_format.fields[n]!)}</li>)}</ul>
      </div>
      {r.required_skills.length > 0 && <p className="small">Helpful skills: {r.required_skills.join(", ")}</p>}
      <p className="small">You get: {creditPromise(r)}</p>
    </div>
  );
}

export function RequestMeta({ r }: { r: ProamRequestView }) {
  return (
    <p className="small muted" style={{ margin: 0 }}>
      {[KINDS[r.kind] ?? r.kind, r.region || "Anywhere",
        r.required_equipment.length ? `needs ${r.required_equipment.map((x) => EQUIPMENT[x] ?? x).join(" or ")}` : "no particular equipment",
        r.deadline ? `due ${formatDay(r.deadline)}` : "no deadline", CREDITS[r.credit_type] ?? r.credit_type].join(" · ")}
    </p>
  );
}

function AmateurDetails({ userId }: { userId: string }) {
  const p = useApi(() => proam.profileOf(userId), [userId]);
  if (p.error) return <p className="small muted">No amateur profile to show.</p>;
  if (!p.data) return <p className="small muted">Loading…</p>;
  return (
    <div className="small stack">
      {p.data.bio && <p style={{ margin: 0 }}>{p.data.bio}</p>}
      <p style={{ margin: 0 }}>{p.data.equipment.map((x) => [EQUIPMENT[x.kind] ?? x.kind, x.detail].filter(Boolean).join(": ")).join("; ") || "No equipment listed"}</p>
      {p.data.skills.length > 0 && <p style={{ margin: 0 }}>Skills: {p.data.skills.join(", ")}</p>}
      {p.data.record.length > 0 && <ul>{p.data.record.map((c, i) => <li key={i}>{c.title} · {CREDITS[c.credit_type] ?? c.credit_type}</li>)}</ul>}
      <div><ReportContent surface="proam:profile" id={userId} what="this profile" /></div>
    </div>
  );
}

/** Another member's amateur profile, fetched only when opened. */
export function AmateurProfileView({ userId, name }: { userId: string; name: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="stack">
      <div className="row"><button type="button" className="btn btn-sm btn-ghost" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} {name}&rsquo;s equipment and record</button></div>
      {open && <AmateurDetails userId={userId} />}
    </div>
  );
}
