"use client";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { BottomSheet } from "./BottomSheet";

export interface SelectOption { value: string; label: ReactNode; /** Plain text for typeahead when `label` is not a string. */ text?: string; disabled?: boolean }

export interface SelectProps {
  /** Controlled value. Leave out (and give `defaultValue`) for an uncontrolled field read through `name` / FormData. */
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  ref?: Ref<HTMLButtonElement>;
  options: SelectOption[];
  /** Pair with <label htmlFor={id}> (getByLabelText works), or pass aria-label. */
  id?: string;
  /** Form field name: a hidden input carries the value, so FormData and plain form posts still see it. */
  name?: string;
  /** Sheet title on phones; defaults to the text of the <label for> or aria-label. */
  label?: string;
  "aria-label"?: string;
  "aria-labelledby"?: string;
  "aria-describedby"?: string;
  disabled?: boolean;
  required?: boolean;
  /** Shown when no option matches `value`. */
  placeholder?: string;
  className?: string;
  /** "field" (default, full-width form control) or "chip" (a compact pill, e.g. a filter "Hot ▾"). */
  look?: "field" | "chip";
}

const PHONE = "(max-width: 680px)";
const isPhone = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(PHONE).matches;
const textOf = (o: SelectOption) => o.text ?? (typeof o.label === "string" || typeof o.label === "number" ? String(o.label) : o.value);

/** Single-choice picker that replaces the native <select> (design rule S11). A button with role="combobox" opens a
 * listbox: a bottom sheet of 52px rows on phones, a popover under the field on wider screens. Keyboard: Enter, Space,
 * Alt+Down or Down opens; Up/Down/Home/End move; typing jumps; Enter/Space picks; Escape or Tab closes. */
export function Select({ value: controlled, defaultValue, onChange, options, id: idProp, name, label, disabled, required,
  placeholder = "Choose…", className, look = "field", ref, ...aria }: SelectProps) {
  const auto = useId();
  const id = idProp ?? `sel${auto}`;
  const listId = `${id}-list`;
  const btn = useRef<HTMLButtonElement | null>(null);
  const [own, setOwn] = useState(defaultValue ?? "");
  // Like a native <select>: an uncontrolled field with no default starts on its first enabled option.
  const value = controlled ?? (own || (defaultValue === undefined ? options.find((o) => !o.disabled)?.value ?? "" : ""));
  const setBtn = useCallback((el: HTMLButtonElement | null) => {
    btn.current = el;
    if (typeof ref === "function") ref(el);
    else if (ref) (ref as { current: HTMLButtonElement | null }).current = el;
  }, [ref]);
  const [open, setOpen] = useState<null | "pop" | "sheet">(null);
  const [up, setUp] = useState(false);
  const selected = options.find((o) => o.value === value);

  const show = useCallback(() => {
    if (disabled) return;
    const el = btn.current;
    if (el && typeof window !== "undefined") {
      const r = el.getBoundingClientRect();
      setUp(r.bottom + 320 > window.innerHeight && r.top > window.innerHeight - r.bottom);
    }
    setOpen(isPhone() ? "sheet" : "pop");
  }, [disabled]);
  const close = useCallback((refocus = true) => {
    setOpen(null);
    if (refocus) btn.current?.focus();
  }, []);
  const pick = (v: string) => { if (v !== value) { setOwn(v); onChange?.(v); } close(); };

  const onButtonKey = (e: KeyboardEvent) => {
    if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) { e.preventDefault(); show(); }
  };
  const title = label ?? aria["aria-label"] ?? (typeof document !== "undefined"
    ? document.querySelector(`label[for="${CSS.escape?.(id) ?? id}"]`)?.textContent ?? "" : "");

  const list = <Listbox id={listId} labelledBy={id} options={options} value={value} onPick={pick}
    onClose={(refocus) => close(refocus)} sheet={open === "sheet"} />;
  return (
    <span className={`kit-select${look === "chip" ? " kit-select-chip" : ""}${className ? ` ${className}` : ""}`}>
      <button ref={setBtn} id={id} type="button" role="combobox" aria-haspopup="listbox" aria-expanded={open !== null}
        aria-controls={listId} aria-required={required || undefined} disabled={disabled} data-value={value} value={value}
        className="kit-select-btn" onClick={() => (open ? close() : show())} onKeyDown={onButtonKey} {...aria}>
        <span className={`kit-select-value${selected ? "" : " is-placeholder"}`}>{selected ? selected.label : placeholder}</span>
        <svg className="kit-select-chev" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" focusable="false">
          <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {name && <input type="hidden" name={name} value={value} />}
      {open === "pop" && <div className={`kit-select-pop${up ? " is-up" : ""}`}>{list}</div>}
      {open === "sheet" && <BottomSheet open onClose={() => close()} title={title || placeholder} width={440}>{list}</BottomSheet>}
    </span>
  );
}

function Listbox({ id, labelledBy, options, value, onPick, onClose, sheet }: {
  id: string; labelledBy: string; options: SelectOption[]; value: string; onPick: (v: string) => void;
  onClose: (refocus: boolean) => void; sheet: boolean;
}) {
  const ref = useRef<HTMLUListElement>(null);
  const enabled = options.filter((o) => !o.disabled);
  const start = Math.max(0, enabled.findIndex((o) => o.value === value));
  const [active, setActive] = useState(enabled[start]?.value ?? "");
  const typed = useRef({ text: "", at: 0 });
  const optId = (v: string) => `${id}-o-${options.findIndex((o) => o.value === v)}`;

  useLayoutEffect(() => { ref.current?.focus({ preventScroll: true }); }, []);
  // In a sheet the focus trap first focuses its close button: take focus back to the list once it settles.
  useEffect(() => {
    if (!sheet) return;
    const f = requestAnimationFrame(() => ref.current?.focus({ preventScroll: true }));
    return () => cancelAnimationFrame(f);
  }, [sheet]);
  useEffect(() => { document.getElementById(optId(active))?.scrollIntoView?.({ block: "nearest" }); });
  // Desktop popover: a click outside closes it (the sheet has its own backdrop).
  useEffect(() => {
    if (sheet) return;
    const down = (e: PointerEvent) => {
      const root = ref.current?.closest(".kit-select");
      if (root && !root.contains(e.target as Node)) onClose(false);
    };
    document.addEventListener("pointerdown", down);
    return () => document.removeEventListener("pointerdown", down);
  }, [sheet, onClose]);

  const move = (to: number) => { const o = enabled[Math.max(0, Math.min(enabled.length - 1, to))]; if (o) setActive(o.value); };
  const onKey = (e: KeyboardEvent) => {
    const i = enabled.findIndex((o) => o.value === active);
    if (e.key === "ArrowDown") { e.preventDefault(); move(i + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(i - 1); }
    else if (e.key === "Home") { e.preventDefault(); move(0); }
    else if (e.key === "End") { e.preventDefault(); move(enabled.length - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); if (active) onPick(active); }
    else if (e.key === "Escape" && !sheet) { e.preventDefault(); e.stopPropagation(); onClose(true); }
    else if (e.key === "Tab" && !sheet) { onClose(false); }
    else if (e.key.length === 1 && /\S/.test(e.key)) {
      const now = Date.now();
      typed.current = { text: (now - typed.current.at < 700 ? typed.current.text : "") + e.key.toLowerCase(), at: now };
      const hit = enabled.find((o) => textOf(o).toLowerCase().startsWith(typed.current.text));
      if (hit) setActive(hit.value);
    }
  };
  return (
    <ul ref={ref} id={id} role="listbox" tabIndex={-1} aria-labelledby={labelledBy} aria-activedescendant={active ? optId(active) : undefined}
      className={`kit-listbox${sheet ? " kit-listbox-sheet" : ""}`} onKeyDown={onKey}>
      {options.map((o) => (
        <li key={o.value} id={optId(o.value)} role="option" aria-selected={o.value === value} aria-disabled={o.disabled || undefined}
          data-value={o.value} className={`kit-option${o.value === active ? " is-active" : ""}`}
          onMouseEnter={() => !o.disabled && setActive(o.value)} onClick={() => !o.disabled && onPick(o.value)}>
          <span className="kit-option-text">{o.label}</span>
          {o.value === value && <span className="kit-option-check" aria-hidden="true">✓</span>}
        </li>
      ))}
    </ul>
  );
}
