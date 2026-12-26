"use client";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Select } from "@/components/kit";
import type { Person } from "@/lib/api/ifwevanish";

/** A label, its control and a hint, wired by id. */
export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: (p: { id: string; "aria-describedby"?: string }) => ReactNode }) {
  const id = useId();
  const hintId = `${id}-h`;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, ...(hint ? { "aria-describedby": hintId } : {}) })}
      {hint && <span id={hintId} className="hint">{hint}</span>}
    </div>
  );
}

export function PersonSelect({ label, people, value, onChange, exclude = [], optional, hint }: {
  label: string; people: Person[]; value: string; onChange: (id: string) => void; exclude?: string[]; optional?: string; hint?: ReactNode;
}) {
  const open = people.filter((p) => p.user_id === value || !exclude.includes(p.user_id));
  return (
    <Field label={label} hint={hint}>
      {(p) => (
        <Select {...p} value={value} onChange={onChange} options={[
          { value: "", label: optional ?? (open.length ? "Choose a person" : "Nobody left to choose"), disabled: !optional },
          ...open.map((x) => ({ value: x.user_id, label: x.display_name })),
        ]} />
      )}
    </Field>
  );
}

export function NumberField({ label, value, onChange, min, max, hint }: { label: string; value: number; onChange: (n: number) => void; min: number; max: number; hint?: ReactNode }) {
  return (
    <Field label={label} hint={hint}>
      {(p) => <input {...p} type="number" inputMode="numeric" min={min} max={max} required value={Number.isNaN(value) ? "" : value} onChange={(e) => onChange(e.target.valueAsNumber)} />}
    </Field>
  );
}

/** One action at a time: busy flag and the error to show next to the button. Never swallows a failure. */
export function useAct() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const running = useRef(false);
  async function act<T>(fn: () => Promise<T>): Promise<T | undefined> {
    if (running.current) return undefined;  // a second tap while the first is on its way
    running.current = true;
    setBusy(true);
    setErr(null);
    try {
      return await fn();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Something went wrong. Try again.");
      return undefined;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, err, act, setErr };
}

/** The error, brought into view and read out: the button that failed may be far down a long form. */
export function Problem({ text }: { text: string | null }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (text) ref.current?.scrollIntoView?.({ block: "nearest" }); }, [text]);
  return text ? <p ref={ref} role="alert" className="alert alert-error">{text}</p> : null;
}
