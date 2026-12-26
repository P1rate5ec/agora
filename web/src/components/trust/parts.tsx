"use client";
// Small shared pieces of the Blind Validation and Outside Testers screens: numbered steps, a form that sends one
// thing, a people picker (nobody types an id), and the box that says what happens now.
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { useApi } from "@/lib/useApi";
import { ErrorState, NowBox, Skeleton, toast } from "@/components/kit";
import { formatDay } from "@/lib/format";
import css from "./trust.module.css";

export const messageOf = (e: unknown): string => {
  const m = e instanceof Error && e.message ? e.message : "Something went wrong. Try again.";
  return m.charAt(0).toUpperCase() + m.slice(1);
};
export const day = (iso: string | null | undefined): string => (iso ? formatDay(iso) : "");
/** "3 days", "1 day", or "less than a day" until a moment; "" when it has passed. */
export function timeLeft(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return "";
  const d = Math.floor(ms / 86_400_000);
  return d === 0 ? "less than a day" : d === 1 ? "1 day" : `${d} days`;
}
/** A typed amount ("120", "99,50") in the smallest unit, or null when it is not one. */
export function toMinor(v: string): number | null {
  const s = v.trim().replace(",", ".");
  if (!s) return 0;
  return /^\d{1,9}(\.\d{1,2})?$/.test(s) ? Math.round(Number(s) * 100) : null;
}

export interface Step { title: string; note?: ReactNode; state: "done" | "current" | "todo" }
export function Steps({ steps, label }: { steps: Step[]; label: string }) {
  return (
    <ol className={css.steps} aria-label={label}>
      {steps.map((s) => (
        <li key={s.title} className={`${css.step} ${s.state === "done" ? css.done : s.state === "current" ? css.current : ""}`} aria-current={s.state === "current" ? "step" : undefined}>
          <div>
            <p className={css.stepTitle}>{s.title}{s.state === "done" && <span className="sr-only"> (done)</span>}</p>
            {s.note && <p className={css.stepNote}>{s.note}</p>}
          </div>
        </li>))}
    </ol>
  );
}

/** The box at the top of a detail page: what happens now, and the one thing to do about it. */
export function NowCard({ title, children }: { title: string; children?: ReactNode }) {
  return <NowBox title={title} tone={/^(your turn|you )|\byour\b/i.test(title) ? "turn" : "wait"}>{children}</NowBox>;
}

/** Runs one action: shows its error in place, says when it worked. Returns true when it did. */
export function useAct(onDone?: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>, done?: string): Promise<boolean> {
    setBusy(true); setError(null);
    try {
      await fn();
      if (done) toast({ message: done, tone: "success" });
      onDone?.();
      return true;
    } catch (e) {
      setError(messageOf(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}
export function ErrorLine({ error }: { error: string | null }) {
  return error ? <p role="alert" className={css.err}>{error}</p> : null;
}

/** One form, one request. `onSend` throws to show an error; the form keeps what was typed. */
export function SendForm({ label, submit, busyLabel = "Sending…", done, onSend, children, disabled }: {
  label: string; submit: string; busyLabel?: string; done?: string; onSend: () => Promise<unknown>; children?: ReactNode; disabled?: boolean;
}) {
  const act = useAct();
  return (
    <form className={css.form} aria-label={label} onSubmit={(e: FormEvent) => { e.preventDefault(); void act.run(onSend, done); }}>
      {children}
      <ErrorLine error={act.error} />
      <div><button type="submit" className="btn btn-primary" disabled={act.busy || disabled}>{act.busy ? busyLabel : submit}</button></div>
    </form>
  );
}

export function TextField({ label, value, onChange, rows, hint, max, required = true, placeholder, inputMode }: {
  label: string; value: string; onChange: (v: string) => void; rows?: number; hint?: ReactNode; max?: number; required?: boolean; placeholder?: string;
  inputMode?: "decimal" | "numeric";
}) {
  const id = useId();
  const p = { id, value, required, maxLength: max, placeholder, inputMode, "aria-describedby": hint ? `${id}-h` : undefined };
  return (
    <div className="field">
      <label htmlFor={id}>{label}{!required && " (optional)"}</label>
      {rows ? <textarea {...p} rows={rows} onChange={(e) => onChange(e.target.value)} /> : <input {...p} onChange={(e) => onChange(e.target.value)} />}
      {hint && <p id={`${id}-h`} className="hint">{hint}</p>}
    </div>
  );
}

export function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode }) {
  return <label className="check"><input type="checkbox" checked={checked} required onChange={(e) => onChange(e.target.checked)} /><span>{children}</span></label>;
}

export function Choice({ name, checked, onPick, title, children }: { name: string; checked: boolean; onPick: () => void; title: string; children: ReactNode }) {
  return (
    <label className={css.choice}>
      <input type="radio" name={name} checked={checked} onChange={onPick} />
      <span><strong>{title}</strong><span>{children}</span></span>
    </label>
  );
}

export interface PickPerson { user_id: string; display_name: string; fields: string[]; methods?: string[] }
/** Search and pick a person. `leftOut` explains why somebody may be missing. */
export function PeoplePicker({ search, keyName, pickLabel, leftOut, onPick, picked, searchLabel, busy }: {
  search: (q: string) => Promise<{ people: PickPerson[]; left_out: boolean }>; keyName: string; pickLabel: string; leftOut: string;
  onPick: (p: PickPerson) => void; picked?: string | null; searchLabel: string; busy?: boolean;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const state = useApi(() => search(q), [q, keyName]);
  return (
    <div>
      {/* Not a <form>: the picker also sits inside other forms. */}
      <div className="field">
        <label htmlFor={id}>{searchLabel}</label>
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input id={id} type="search" value={text} placeholder="A name, field or method" style={{ flex: 1, minWidth: 0 }} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setQ(text.trim()); } }} />
          <button type="button" className="btn" onClick={() => setQ(text.trim())}>Search</button>
        </div>
      </div>
      {state.error ? <ErrorState message={state.error} onRetry={state.reload} compact />
        : state.loading || !state.data ? <Skeleton variant="row" count={2} label="Looking for people" />
        : <>
          {state.data.people.length === 0 && <p className="muted" role="status">{q ? "Nobody found. Try another name, field or method." : "No suggestions yet. Search for a name, field or method."}</p>}
          <ul className={`${css.list} ${css.people}`} aria-label="People">
            {state.data.people.map((p) => (
              <li key={p.user_id} className={css.person}>
                <div><strong>{p.display_name}</strong><span className={css.sub}>{[...p.fields, ...(p.methods ?? [])].slice(0, 5).join(", ")}</span></div>
                <button type="button" className="btn btn-sm" disabled={busy} aria-pressed={picked === undefined ? undefined : picked === p.user_id}
                  aria-label={`${pickLabel} ${p.display_name}`} onClick={() => onPick(p)}>{picked === p.user_id ? "Chosen" : pickLabel}</button>
              </li>))}
          </ul>
          {state.data.left_out && <p className="muted small" style={{ marginTop: 8 }}>{leftOut}</p>}
        </>}
    </div>
  );
}
