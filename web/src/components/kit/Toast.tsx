"use client";
import { useEffect, useRef, useSyncExternalStore } from "react";

export type ToastTone = "info" | "success" | "warning" | "error";
export interface ToastOptions {
  message: string;
  tone?: ToastTone;
  /** One action button, e.g. { label: "Undo", onAction }. The toast closes after the action runs. */
  action?: { label: string; onAction: () => void };
  /** Milliseconds before it closes by itself (default 4000; 6000 with an action; 0 = stays until closed). */
  duration?: number;
}
export interface ToastItem extends Required<Pick<ToastOptions, "message" | "tone" | "duration">> {
  id: number;
  action?: ToastOptions["action"];
}

// A tiny module store: toast() works from any component, event handler or async callback, with or without the
// <Toaster/> mounted (the app shell mounts one; tests may mount their own).
let items: ToastItem[] = [];
let seq = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const MAX = 3;

/** Shows a snackbar. Returns its id (for dismissToast). */
export function toast(opts: ToastOptions | string): number {
  const o = typeof opts === "string" ? { message: opts } : opts;
  const id = ++seq;
  const duration = o.duration ?? (o.action ? 6000 : 4000);
  items = [...items, { id, message: o.message, tone: o.tone ?? "info", duration, action: o.action }].slice(-MAX);
  emit();
  return id;
}
/** "Saved. [Undo]": a success toast whose Undo button calls `onUndo`. */
toast.undo = (message: string, onUndo: () => void, label = "Undo") => toast({ message, tone: "success", action: { label, onAction: onUndo } });
export function dismissToast(id: number): void {
  if (!items.some((t) => t.id === id)) return;
  items = items.filter((t) => t.id !== id);
  emit();
}
/** Test helper: drop every toast. */
export function clearToasts(): void { items = []; emit(); }

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const snapshot = () => items;
const empty: ToastItem[] = [];

/** Hook form: `const toast = useToast(); toast.undo("Post hidden", restore)`. */
export function useToast(): typeof toast { return toast; }

/** Renders the toasts, bottom-centre above the bottom nav (top-right on desktop). Polite live region; errors are
 * assertive. Timers pause while the pointer or keyboard focus is on a toast. */
export function Toaster({ label = "Notifications", closeLabel = "Dismiss" }: { label?: string; closeLabel?: string }) {
  const list = useSyncExternalStore(subscribe, snapshot, () => empty);
  return (
    <section className="kit-toaster" aria-label={label}>
      <div role="status" aria-live="polite" className="kit-toast-list">
        {list.filter((t) => t.tone !== "error").map((t) => <ToastView key={t.id} t={t} closeLabel={closeLabel} />)}
      </div>
      <div role="alert" aria-live="assertive" className="kit-toast-list">
        {list.filter((t) => t.tone === "error").map((t) => <ToastView key={t.id} t={t} closeLabel={closeLabel} />)}
      </div>
    </section>
  );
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
        <button type="button" className="kit-toast-action" onClick={() => { dismissToast(t.id); t.action!.onAction(); }}>
          {t.action.label}
        </button>
      )}
      <button type="button" className="kit-icon-btn kit-toast-close" aria-label={closeLabel} onClick={() => dismissToast(t.id)}>
        <span aria-hidden="true">×</span>
      </button>
    </div>
  );
}
