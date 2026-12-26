"use client";
/** Small pieces the deal screens (Look Then Pay, Idea Market) share: money, people, steps, reports. */
import Link from "next/link";
import { useCallback, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Avatar, BottomSheet, EmptyState, Select } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { Async } from "@/components/ui";
import { REPORT_REASONS } from "@/lib/api/moderation";
import { REASON_LABELS } from "@/lib/api/safety";
import { profile } from "@/lib/api/profile";
import { getSession } from "@/lib/auth/session";
import { formatAbsolute, formatDate } from "@/lib/format";
import type { GlyphName } from "@/lib/glyphs";
import { useApi, type ApiState } from "@/lib/useApi";
import "@/styles/deals.css";

/** "€250.00 EUR": the exact amount, with the currency code because "$" alone is not one currency. */
export function money(minor: number, currency: string): string {
  try {
    return `${new Intl.NumberFormat("en-US", { style: "currency", currency, currencyDisplay: "narrowSymbol" }).format(minor / 100)} ${currency}`;
  } catch {
    return `${(minor / 100).toFixed(2)} ${currency}`;
  }
}
/** Typed text to whole cents; null when it is not an amount (more than two decimals, letters, empty). */
export function parseMoney(text: string): number | null {
  const t = text.trim().replace(/[\s,'](?=\d{3}(\D|$))/g, "").replace(",", ".");
  const m = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(t);
  return m ? Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0")) : null;
}
export const amountText = (minor: number | null | undefined): string => (minor ? (minor / 100).toFixed(2) : "");

export function fileSize(bytes: number): string {
  return bytes < 1024 ? `${bytes} bytes` : bytes < 1024 * 1024 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const errorText = (e: unknown) => {
  const s = e instanceof Error && e.message ? e.message : "Something went wrong. Try again.";
  return s.charAt(0).toUpperCase() + s.slice(1);
};
/** One action at a time, with its error on screen. `run` resolves to true when the action worked. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const on = useRef(false);
  const run = useCallback(async (fn: () => Promise<unknown>): Promise<boolean> => {
    if (on.current) return false;
    on.current = true;
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      on.current = false;
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
export function Problem({ error }: { error: string | null }) {
  return error ? <p role="alert" className="alert alert-error">{error}</p> : null;
}

/** The person's name; "You" for the viewer, "A member" when their profile cannot be read. */
export function usePersonName(id: string | undefined): string {
  const me = getSession()?.userId;
  const p = useApi(() => (id && id !== me ? profile.get(id) : Promise.resolve(null)), [id, me]);
  if (!id) return "A member";
  return id === me ? "You" : p.data?.display_name || "A member";
}
export function Person({ id, prefix }: { id: string; prefix?: string }) {
  const name = usePersonName(id);
  const body = <><Avatar name={name} userId={id} size="xs" /><span>{prefix ? <span className="muted">{prefix} </span> : null}{name}</span></>;
  return name === "You" ? <span className="deal-person">{body}</span> : <Link className="deal-person" href={`/profile/${encodeURIComponent(id)}`}>{body}</Link>;
}

/** What happens next: the most important box of a deal page. `tone="turn"` when the viewer has to act. */
export function NextStep({ title, text, glyph = "wait", tone = "wait", children }: {
  title: string; text?: ReactNode; glyph?: GlyphName; tone?: "turn" | "wait" | "good" | "ended"; children?: ReactNode;
}) {
  return (
    <section className="card deal-next stack" data-tone={tone} aria-label="What happens next">
      <h2 className="deal-next-title"><Glyph k={glyph} /> <span>{title}</span></h2>
      {text && <p>{text}</p>}
      {children}
    </section>
  );
}

export type StepState = "done" | "now" | "ahead" | "stopped";
const STATE_WORDS: Record<StepState, string> = { done: "Done", now: "Next", ahead: "Later", stopped: "Ended" };
export function Steps({ items, label }: { items: { label: string; at?: string; state: StepState }[]; label: string }) {
  return (
    <ol className="deal-steps" aria-label={label}>
      {items.map((s, i) => (
        <li key={i} data-state={s.state} aria-current={s.state === "now" ? "step" : undefined}>
          <span className="deal-dot" aria-hidden="true">{s.state === "done" ? <Glyph k="done" size="sm" /> : s.state === "stopped" ? <Glyph k="stop" size="sm" /> : null}</span>
          <span><span className="sr-only">{STATE_WORDS[s.state]}: </span>{s.label}</span>
          {s.at && <time className="small muted" dateTime={s.at} title={formatAbsolute(s.at)}>{formatDate(s.at)}</time>}
        </li>
      ))}
    </ol>
  );
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return <dl className="deal-facts">{items.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

/** An amount with its currency. The value is the typed text; parse it with `parseMoney`. */
export function MoneyField({ id, label, value, onChange, currency, onCurrency, currencies, hint, invalid }: {
  id: string; label: string; value: string; onChange: (v: string) => void; currency: string; onCurrency: (c: string) => void; currencies: readonly string[];
  hint?: ReactNode; invalid?: string | null;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="deal-money">
        <input id={id} inputMode="decimal" autoComplete="off" placeholder="0.00" value={value} onChange={(e) => onChange(e.target.value)}
          aria-invalid={!!invalid || undefined} aria-describedby={`${id}-h`} />
        <Select aria-label={`Currency of ${label.toLowerCase()}`} value={currency} onChange={onCurrency} options={currencies.map((c) => ({ value: c, label: c }))} />
      </div>
      <span id={`${id}-h`} className={invalid ? "hint alert-error-text" : "hint"} role={invalid ? "alert" : undefined}>{invalid || hint}</span>
    </div>
  );
}

/** "Report" in a sheet; `send` posts to the feature's own report route. */
export function ReportButton({ what, send }: { what: string; send: (reason: string, details: string) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  const [reason, setReason] = useState<string>(REPORT_REASONS[0]);
  const [details, setDetails] = useState("");
  const a = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await a.run(() => send(reason, details.trim()))) { setOpen(false); setSent(true); }
  }
  return (
    <>
      <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(true)} disabled={sent}><Glyph k="report" /> {sent ? "Reported" : "Report"}</button>
      {sent && <span role="status" className="small muted">Thanks. Our moderators will look at it.</span>}
      <BottomSheet open={open} onClose={() => setOpen(false)} title={`Report ${what}`}>
        <form className="stack" onSubmit={(e) => void submit(e)}>
          <div className="field"><label htmlFor="deal-report-reason">Reason</label>
            <Select id="deal-report-reason" value={reason} onChange={setReason} options={REPORT_REASONS.map((r) => ({ value: r, label: REASON_LABELS[r] ?? r }))} /></div>
          <div className="field"><label htmlFor="deal-report-details">Details (optional)</label>
            <textarea id="deal-report-details" rows={3} maxLength={400} value={details} onChange={(e) => setDetails(e.target.value)} /></div>
          <Problem error={a.error} />
          <div><button className="btn btn-primary" type="submit" disabled={a.busy}>{a.busy ? "Sending…" : "Send report"}</button></div>
        </form>
      </BottomSheet>
    </>
  );
}

/** One record's page: loading, trouble, or a plain word when it is not there (or not for this member). */
export function One<T>({ state, title, back, children }: { state: ApiState<T>; title: string; back: { href: string; label: string }; children: (d: T) => ReactNode }) {
  if (!state.data && state.error && /not found/i.test(state.error))
    return <EmptyState glyph="search" title={title} text="It may have been taken down, or it is not open to you." actions={[{ label: back.label, href: back.href }]} />;
  return <Async state={state} skeletonCount={2}>{children}</Async>;
}
