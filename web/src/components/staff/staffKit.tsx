"use client";
// Shared parts of the staff screens: who is asking (moderator or admin), loading a staff list with its denied, two-step
// and switched-off states, and the confirm sheet every consequential action goes through.
import { useId, useState, type ReactNode } from "react";
import { account } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import { useApi, useQuery } from "@/lib/useApi";
import { getSession, sessionRoles } from "@/lib/auth/session";
import { StaffStepUp } from "@/components/StaffStepUp";
import { Dialog, EmptyState, ErrorState, Select, Skeleton, toast } from "@/components/kit";

/** The staff role this sign-in carries. Only decides what is shown: the server checks every call again. */
export function useStaffRole(): { ready: boolean; admin: boolean; staff: boolean } {
  const me = useQuery(["account", "me"], () => account.me());
  const roles = me.data?.roles ?? [];
  const admin = roles.includes("admin");
  return { ready: !!me.data || !!me.error, admin, staff: admin || roles.includes("moderator") };
}

export type StaffRefusal = "step_up" | "denied";
/** What a 403 from a staff route means. The role checks answer "admin only" / "moderators only"; for someone whose
 * sign-in carries that role it was withheld (two-step sign-in too old). Any other 403 is a rule with its own words. */
export function refusalOf(e: unknown): StaffRefusal | null {
  if (!(e instanceof ApiError) || e.status !== 403) return null;
  const roles = sessionRoles(getSession());
  if (/^admin only/i.test(e.message)) return roles.includes("admin") ? "step_up" : "denied";
  if (/^moderators only/i.test(e.message)) return roles.includes("admin") || roles.includes("moderator") ? "step_up" : "denied";
  return null;
}

/** Words for a failed staff action. The server's own sentence is kept where it says which rule stopped it. */
export function staffErrorText(e: unknown, fallback = "That did not work. Nothing was changed. Try again."): string {
  if (!(e instanceof ApiError)) return fallback;
  if (refusalOf(e) === "denied") return "Your staff role does not cover this.";
  if ([0, 400, 403, 409, 422, 429, 503].includes(e.status) && e.message) return e.message.charAt(0).toUpperCase() + e.message.slice(1);
  if (e.status === 404) return "Not found. It may have been handled already: reload the list.";
  return fallback;
}

export interface StaffList<T> { data: T | undefined; error: boolean; refusal: StaffRefusal | null; off: boolean; reload: () => void }
type Answer<T> = { ok: T } | { refusal: StaffRefusal } | { off: true };

export function useStaffList<T>(fn: () => Promise<T>, deps: unknown[] = []): StaffList<T> {
  const q = useApi<Answer<T>>(async () => {
    try {
      return { ok: await fn() };
    } catch (e) {
      const refusal = refusalOf(e);
      if (refusal) return { refusal };
      if (e instanceof ApiError && e.status === 404) return { off: true };
      throw e;
    }
  }, deps);
  const a = q.data;
  return { data: a && "ok" in a ? a.ok : undefined, error: !!q.error, refusal: a && "refusal" in a ? a.refusal : null,
    off: !!a && "off" in a, reload: q.reload };
}

/** One staff task as a card: heading, one line on what it is for, a refresh button and every state of its list. */
export function StaffPanel<T>({ title, note, role = "moderator", state, empty, isEmpty, filter, actions, children }: {
  title: string; note?: ReactNode; role?: "moderator" | "admin"; state?: StaffList<T>; empty?: string;
  isEmpty?: (d: T) => boolean; /** Which part of the list to show; stays above it. */
  filter?: ReactNode; actions?: ReactNode; children?: ReactNode | ((d: T) => ReactNode);
}) {
  const id = useId();
  return (
    <section className="card stack staff-panel" aria-labelledby={id}>
      <div className="spread">
        <h2 id={id} className="gh">{title}</h2>
        <span className="row">
          {role === "admin" && <span className="tag">admin</span>}
          {state && <button type="button" className="btn btn-sm btn-ghost" onClick={state.reload} aria-label={`Refresh ${title}`}>Refresh</button>}
        </span>
      </div>
      {note && <p className="small muted flush">{note}</p>}
      {filter && !state?.refusal && !state?.off && <div className="row">{filter}</div>}
      {!state ? (children as ReactNode)
        : state.refusal === "step_up" ? <StaffStepUp />
        : state.refusal === "denied" ? <EmptyState compact glyph="private" title={role === "admin" ? "Admins only" : "Staff only"} text="Your staff role does not cover this." />
        : state.off ? <EmptyState compact title="Switched off" text="This feature is not switched on, so there is nothing to handle." />
        : state.error ? <ErrorState compact message={`Could not load: ${title.toLowerCase()}.`} onRetry={state.reload} />
        : state.data === undefined ? <Skeleton variant="line" count={3} label={`Loading ${title.toLowerCase()}`} />
        : isEmpty?.(state.data) ? <p className="small muted flush" role="status">{empty ?? "Nothing is waiting."}</p>
        : typeof children === "function" ? children(state.data) : children}
      {actions && !state?.refusal && !state?.off && <div className="row">{actions}</div>}
    </section>
  );
}

export function StaffRows({ label, children }: { label: string; children: ReactNode }) {
  return <ul className="plain staff-rows" aria-label={label}>{children}</ul>;
}

/** One item of a staff list: what it is, details below it, buttons at the end (below the text on phones). */
export function StaffRow({ title, tags, meta, children, actions, label }: {
  title: ReactNode; tags?: ReactNode; meta?: ReactNode; children?: ReactNode; actions?: ReactNode; label?: string;
}) {
  return (
    <li className="staff-row" aria-label={label}>
      <div className="staff-row-main">
        <p className="staff-row-title">{title}{tags && <span className="row staff-row-tags">{tags}</span>}</p>
        {meta && <p className="small muted flush">{meta}</p>}
        {children}
      </div>
      {actions && <div className="row staff-row-acts">{actions}</div>}
    </li>
  );
}

export interface ActionField {
  name: string; label: string; hint?: string; type?: "text" | "number"; options?: { value: string; label: string }[];
  required?: boolean; initial?: string; min?: number; max?: number; maxLength?: number;
  /** Text of several lines (kept as typed). */
  multiline?: boolean;
  /** An access key: hidden while typing, never offered to a password manager. */
  secret?: boolean;
}

const MIN_REASON = 10;

/** A button that opens a sheet saying exactly what will happen, asks for the reason the staff log keeps (`reason`) and
 * any other fields, and only then calls `run`. `run` returns the sentence to show when it worked. */
export function StaffAction({ label, name, title, effect, confirm, reason = false, reasonLabel, maxReason = 300, fields = [], danger = false, primary = false,
  disabled, run, onDone }: {
  label: string;
  /** Accessible name when several rows have the same button. */
  name?: string;
  title: string; effect: ReactNode | ((v: Record<string, string>) => ReactNode); confirm: string; reason?: boolean; reasonLabel?: string;
  /** Longest reason the server takes. */
  maxReason?: number;
  fields?: ActionField[]; danger?: boolean; primary?: boolean; disabled?: boolean;
  run: (v: Record<string, string>) => Promise<string>; onDone?: () => void;
}) {
  const id = useId();
  const blank = () => Object.fromEntries([...fields.map((f) => [f.name, f.initial ?? f.options?.[0]?.value ?? ""]), ["reason", ""]]) as Record<string, string>;
  const [open, setOpen] = useState(false);
  const [v, setV] = useState<Record<string, string>>(blank);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  const set = (k: string, x: string) => setV((cur) => ({ ...cur, [k]: x }));

  function problem(): string | null {
    for (const f of fields) {
      const x = (v[f.name] ?? "").trim();
      if (f.required && !x) return `Fill in: ${f.label.toLowerCase()}.`;
      if (x && f.type === "number") {
        const n = Number(x);
        if (!Number.isFinite(n) || (f.min !== undefined && n < f.min) || (f.max !== undefined && n > f.max)) {
          return `${f.label}: enter a number${f.min !== undefined ? ` from ${f.min}` : ""}${f.max !== undefined ? ` to ${f.max}` : ""}.`;
        }
      }
    }
    if (reason && (v.reason ?? "").trim().length < MIN_REASON) return `Write a reason of at least ${MIN_REASON} characters.`;
    return null;
  }
  async function go() {
    const p = problem();
    setErr(p);
    if (p || busy) return;
    setBusy(true);
    try {
      const said = await run(Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x.trim()])));
      setOpen(false);
      toast({ message: said, tone: "success" });
      onDone?.();
    } catch (e) {
      if (refusalOf(e) === "step_up") setStepUp(true);
      else setErr(staffErrorText(e));
    } finally {
      setBusy(false);
    }
  }
  const body = open ? (typeof effect === "function" ? effect(v) : effect) : null;
  return (
    <>
      <button type="button" className={`btn btn-sm${danger ? " btn-danger" : primary ? " btn-primary" : ""}`} aria-label={name} disabled={disabled}
        onClick={() => { setV(blank()); setErr(null); setStepUp(false); setOpen(true); }}>{label}</button>
      <Dialog open={open} onClose={() => { if (!busy) setOpen(false); }} title={title}
        footer={<div className="row staff-dialog-acts">
          <button type="button" className="btn" disabled={busy} onClick={() => setOpen(false)}>Cancel</button>
          <button type="submit" form={`${id}-f`} className={`btn ${danger ? "btn-danger" : "btn-primary"}`} disabled={busy}>{busy ? "Working…" : confirm}</button>
        </div>}>
        <form id={`${id}-f`} className="stack" noValidate onSubmit={(e) => { e.preventDefault(); void go(); }}>
          <div className="staff-effect">{body}</div>
          {fields.map((f) => (
            <div key={f.name} className="field">
              <label htmlFor={`${id}-${f.name}`}>{f.label}{f.required ? "" : " (optional)"}</label>
              {f.options ? <Select id={`${id}-${f.name}`} value={v[f.name] ?? ""} options={f.options} onChange={(x) => set(f.name, x)} />
                : f.multiline ? <textarea id={`${id}-${f.name}`} rows={4} value={v[f.name] ?? ""} maxLength={f.maxLength ?? 2000} required={f.required}
                    aria-describedby={f.hint ? `${id}-${f.name}-h` : undefined} onChange={(e) => set(f.name, e.target.value)} />
                : <input id={`${id}-${f.name}`} value={v[f.name] ?? ""} maxLength={f.maxLength ?? 200} required={f.required}
                    type={f.secret ? "password" : "text"} autoComplete={f.secret ? "new-password" : "off"} inputMode={f.type === "number" ? "decimal" : undefined} aria-describedby={f.hint ? `${id}-${f.name}-h` : undefined}
                    onChange={(e) => set(f.name, e.target.value)} />}
              {f.hint && <p id={`${id}-${f.name}-h`} className="small muted flush">{f.hint}</p>}
            </div>
          ))}
          {reason && (
            <div className="field">
              <label htmlFor={`${id}-reason`}>{reasonLabel ?? "Reason (kept in the staff log)"}</label>
              <textarea id={`${id}-reason`} rows={2} value={v.reason ?? ""} maxLength={maxReason} required aria-describedby={`${id}-reason-h`}
                onChange={(e) => set("reason", e.target.value)} />
              <p id={`${id}-reason-h`} className="small muted flush">At least {MIN_REASON} characters.</p>
            </div>
          )}
          {stepUp && <StaffStepUp />}
          {err && <p role="alert" className="alert alert-error flush">{err}</p>}
        </form>
      </Dialog>
    </>
  );
}

/** A member or record id: short enough to read, whole for copying and for screen readers. */
export function Id({ children }: { children: string | null | undefined }) {
  return children ? <code className="small staff-id">{children}</code> : <span className="muted">none</span>;
}

/** "chat.add_members" / "keycloak_logout" as words. */
export const words = (s: string) => s.replace(/[._]+/g, " ");
