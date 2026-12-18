"use client";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { EXIT_MS, canAnimate } from "./motion";

export type ToastTone = "info" | "success" | "warning" | "error";
export interface ToastOptions {
  message: string;
  tone?: ToastTone;
  /** One action button, e.g. { label: "Undo", onAction }. The toast closes after the action runs. */
  action?: { label: string; onAction: () => void };
  /** Milliseconds before it closes by itself (default 4000; 6000 with an action; 0 = stays until closed). */
  duration?: number;
  /** Runs once when the toast leaves for any reason except its action being pressed: timed out, closed, dismissed,
   * pushed out by newer toasts, or cleared. Use it to send a deferred call exactly when the undo window ends. */
  onClose?: () => void;
}
export interface ToastItem extends Required<Pick<ToastOptions, "message" | "tone" | "duration">> {
  id: number;
  action?: ToastOptions["action"];
  onClose?: () => void;
}

// A tiny module store: toast() works from any component, event handler or async callback, with or without the
// <Toaster/> mounted (the app shell mounts one; tests may mount their own).
let items: ToastItem[] = [];
let seq = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
/** One toast at a time (M2): a newer one replaces the current one (whose onClose still runs). */
const MAX = 1;

// Toasts that just left, kept on screen (inert, hidden from assistive tech) while their exit plays.
let leaving: ToastItem[] = [];
function retire(gone: ToastItem[]): void {
  if (!gone.length || !canAnimate()) return;
  leaving = [...leaving, ...gone];
  emit();
  window.setTimeout(() => { leaving = leaving.filter((x) => !gone.includes(x)); emit(); }, EXIT_MS);
}

/** Calls each leaving toast's onClose once (never throws into the caller). */
function closed(gone: ToastItem[]): void {
  for (const t of gone) {
    try { t.onClose?.(); } catch (e) { console.error(e); }
  }
}

/** Shows a snackbar. Returns its id (for dismissToast). */
export function toast(opts: ToastOptions | string): number {
  const o: ToastOptions = typeof opts === "string" ? { message: opts } : opts;
  const id = ++seq;
  const duration = o.duration ?? (o.action ? 6000 : 4000);
  const all = [...items, { id, message: o.message, tone: o.tone ?? "info", duration, action: o.action, onClose: o.onClose }];
  const evicted = all.slice(0, Math.max(0, all.length - MAX));
  items = all.slice(-MAX);
  emit();
  retire(evicted);
  closed(evicted);
  return id;
}
/** "Saved. [Undo]": a success toast whose Undo button calls `onUndo`. */
toast.undo = (message: string, onUndo: () => void, label = "Undo") => toast({ message, tone: "success", action: { label, onAction: onUndo } });
/** Closes a toast (its onClose runs). */
export function dismissToast(id: number): void { remove(id, false); }
function remove(id: number, byAction: boolean): void {
  const t = items.find((x) => x.id === id);
  if (!t) return;
  items = items.filter((x) => x.id !== id);
  emit();
  retire([t]);
  if (!byAction) closed([t]);
}
/** Drop every toast (their onClose callbacks run). Tests call it in afterEach. */
export function clearToasts(): void { const gone = items; items = []; leaving = []; emit(); closed(gone); }

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const snapshot = () => items;
const leavingSnapshot = () => leaving;
const empty: ToastItem[] = [];

/** Hook form: `const toast = useToast(); toast.undo("Post hidden", restore)`. */
export function useToast(): typeof toast { return toast; }

/** Renders the toasts, bottom-centre above the bottom nav (top-right on desktop). Polite live region; errors are
 * assertive. Timers pause while the pointer or keyboard focus is on a toast. */
export function Toaster({ label = "Notifications", closeLabel = "Dismiss" }: { label?: string; closeLabel?: string }) {
  const list = useSyncExternalStore(subscribe, snapshot, () => empty);
  const gone = useSyncExternalStore(subscribe, leavingSnapshot, () => empty);
  const place = useSheetAvoidance(list.length > 0 || gone.length > 0);
  return (
    <section className="kit-toaster" aria-label={label} data-over-sheet={place?.mode}
      style={place?.mode === "above" ? { ["--toast-bottom" as string]: `${place.bottom}px` } : undefined}>
      <div role="status" aria-live="polite" className="kit-toast-list">
        {list.filter((t) => t.tone !== "error").map((t) => <ToastView key={t.id} t={t} closeLabel={closeLabel} />)}
      </div>
      <div role="alert" aria-live="assertive" className="kit-toast-list">
        {list.filter((t) => t.tone === "error").map((t) => <ToastView key={t.id} t={t} closeLabel={closeLabel} />)}
      </div>
      {gone.length > 0 && (
        <div className="kit-toast-ghosts" aria-hidden="true" inert>
          {gone.map((t) => (
            <div key={t.id} className={`kit-toast kit-toast-${t.tone} is-leaving`}>
              <span className="kit-toast-msg">{t.message}</span>
              {t.action && <span className="kit-toast-action">{t.action.label}</span>}
              <span className="kit-icon-btn kit-toast-close"><span aria-hidden="true">×</span></span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

/** While a sheet or dialog is open, toasts must not cover its content (M3): they sit just above its top edge, or at
 * the top of the screen when the sheet fills it. Watches <body> for sheets coming and going while a toast shows. */
function useSheetAvoidance(active: boolean): { mode: "above" | "top"; bottom: number } | null {
  const [place, setPlace] = useState<{ mode: "above" | "top"; bottom: number } | null>(null);
  useEffect(() => {
    if (!active || typeof MutationObserver === "undefined") return;
    const measure = () => {
      const sheets = [...document.querySelectorAll<HTMLElement>(".kit-sheet")];
      const sheet = sheets[sheets.length - 1];
      if (!sheet) { setPlace(null); return; }
      const r = sheet.getBoundingClientRect();
      const room = 72;
      if (window.innerHeight - r.bottom >= room) setPlace(null);
      else if (r.top >= room) setPlace({ mode: "above", bottom: Math.round(window.innerHeight - r.top + 8) });
      else setPlace({ mode: "top", bottom: 0 });
    };
    const first = requestAnimationFrame(measure);
    const mo = new MutationObserver(measure);
    mo.observe(document.body, { childList: true });
    window.addEventListener("resize", measure);
    return () => { cancelAnimationFrame(first); mo.disconnect(); window.removeEventListener("resize", measure); setPlace(null); };
  }, [active]);
  return active ? place : null;
}

function ToastView({ t, closeLabel }: { t: ToastItem; closeLabel: string }) {
  const paused = useRef(false);
  const left = useRef(t.duration);
  useEffect(() => {
    if (!t.duration) return;
    let last = Date.now();
    const iv = window.setInterval(() => {
      const now = Date.now();
      if (!paused.current) left.current -= now - last;
      last = now;
      if (left.current <= 0) dismissToast(t.id);
    }, 100);
    return () => window.clearInterval(iv);
  }, [t.id, t.duration]);
  const hold = () => { paused.current = true; };
  const release = () => { paused.current = false; };
  return (
    <div className={`kit-toast kit-toast-${t.tone}`} onPointerEnter={hold} onPointerLeave={release} onFocus={hold} onBlur={release}>
      <span className="kit-toast-msg">{t.message}</span>
      {t.action && (
        <button type="button" className="kit-toast-action" onClick={() => { remove(t.id, true); t.action!.onAction(); }}>
          {t.action.label}
        </button>
      )}
      <button type="button" className="kit-icon-btn kit-toast-close" aria-label={closeLabel} onClick={() => dismissToast(t.id)}>
        <span aria-hidden="true">×</span>
      </button>
    </div>
  );
}
