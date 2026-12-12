"use client";
import { useId, useRef, type InputHTMLAttributes, type KeyboardEvent, type ReactNode } from "react";

/** On/off switch (S11): a real checkbox with role="switch", so forms, labels and `toBeChecked()` keep working.
 * Use for settings that apply at once; use a plain checkbox (styled by the kit) for "pick several" lists. */
export function Switch({ className, ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "role">) {
  return <input type="checkbox" role="switch" className={`kit-switch${className ? ` ${className}` : ""}`} {...props} />;
}

/** A settings row: label (and hint) on the left, the switch on the right; the whole row is the tap target. The switch
 * is named by the label and described by the hint. */
export function SwitchRow({ label, hint, className, ...props }: { label: ReactNode; hint?: ReactNode } & Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "role">) {
  const auto = useId();
  const id = props.id ?? `sw${auto}`;
  return (
    <label className={`kit-switch-row${className ? ` ${className}` : ""}`} htmlFor={id}>
      <span className="kit-switch-text">
        <span id={`${id}-l`} className="kit-switch-label">{label}</span>
        {hint && <span id={`${id}-h`} className="kit-switch-hint">{hint}</span>}
      </span>
      <Switch id={id} aria-labelledby={`${id}-l`} aria-describedby={hint ? `${id}-h` : undefined} {...props} />
    </label>
  );
}

export interface SegmentOption { value: string; label: ReactNode; /** Accessible name when `label` is not text. */ name?: string }

/** Two to four mutually exclusive choices shown at once (S11): role="radiogroup", arrow keys move and select. */
export function SegmentedControl({ value, onChange, options, label, className, size = "md" }: {
  value: string; onChange: (v: string) => void; options: SegmentOption[]; label: string; className?: string; size?: "sm" | "md";
}) {
  const ref = useRef<HTMLDivElement>(null);
  const onKey = (e: KeyboardEvent) => {
    const i = options.findIndex((o) => o.value === value);
    let n = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") n = (i + 1) % options.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") n = (i - 1 + options.length) % options.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = options.length - 1;
    if (n < 0) return;
    e.preventDefault();
    onChange(options[n]!.value);
    ref.current?.querySelectorAll<HTMLElement>("[role=radio]")[n]?.focus();
  };
  return (
    <div ref={ref} role="radiogroup" aria-label={label} className={`kit-seg kit-seg-${size}${className ? ` ${className}` : ""}`} onKeyDown={onKey}
      style={{ ["--seg-n" as string]: options.length }}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button key={o.value} type="button" role="radio" aria-checked={on} aria-label={o.name} tabIndex={on ? 0 : -1}
            className="kit-seg-btn" onClick={() => onChange(o.value)}>{o.label}</button>
        );
      })}
    </div>
  );
}
