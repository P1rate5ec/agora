"use client";
import { useEffect, useRef, type RefObject } from "react";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), '
  + 'textarea:not([disabled]), [tabindex]:not([tabindex="-1"]), summary';

export function focusables(root: HTMLElement): HTMLElement[] {
  return [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => !el.closest("[inert]") && el.getAttribute("aria-hidden") !== "true");
}

/** Active traps, oldest first. Only the newest (the top layer: an inner sheet over a sheet) handles keys. */
const traps: object[] = [];
const isTop = (t: object) => traps[traps.length - 1] === t;

/** While `active`: moves focus into `ref` (the `initial` element, else the first focusable, else the container),
 * keeps Tab / Shift+Tab inside, calls `onEscape` on Escape, and gives focus back to whatever had it on release.
 * Layers: only the most recently activated trap handles keys, so Escape closes one layer at a time. Escape is read
 * after the page's own handlers (bubble phase): a control that handles Escape itself (an open Select listbox calls
 * `stopPropagation` / `preventDefault`) closes first and the sheet around it stays open. */
export function useFocusTrap(ref: RefObject<HTMLElement | null>, active: boolean, opts: {
  onEscape?: () => void; initial?: RefObject<HTMLElement | null>; restoreFocus?: boolean;
} = {}): void {
  const { initial, restoreFocus = true } = opts;
  const escape = useRef(opts.onEscape);
  useEffect(() => { escape.current = opts.onEscape; });
  useEffect(() => {
    if (!active) return;
    const root = ref.current;
    if (!root) return;
    const before = document.activeElement as HTMLElement | null;
    const first = initial?.current ?? focusables(root)[0] ?? root;
    if (!root.contains(document.activeElement)) first.focus({ preventScroll: true });
    const token = {};
    traps.push(token);
    const onEscape = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !escape.current || !isTop(token) || e.defaultPrevented) return;
      e.preventDefault();
      e.stopPropagation();
      escape.current();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Tab" || !isTop(token)) return;
      const list = focusables(root);
      if (!list.length) { e.preventDefault(); root.focus(); return; }
      const head = list[0]!, tail = list[list.length - 1]!;
      const at = document.activeElement;
      if (e.shiftKey && (at === head || at === root)) { e.preventDefault(); tail.focus(); }
      else if (!e.shiftKey && at === tail) { e.preventDefault(); head.focus(); }
      else if (!root.contains(at)) { e.preventDefault(); head.focus(); }
    };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("keydown", onEscape);
      const at = traps.indexOf(token);
      if (at >= 0) traps.splice(at, 1);
      if (restoreFocus && before && document.contains(before)) before.focus({ preventScroll: true });
    };
    // Re-run only when the trap turns on or off (Escape is read through a ref, so it is always the latest callback).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);
}

let locks = 0;
let saved = "";
/** Locks page scroll while `active` (counted, so a sheet over the drawer releases correctly). */
export function useScrollLock(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    const body = document.body;
    if (locks++ === 0) { saved = body.style.overflow; body.style.overflow = "hidden"; body.dataset.scrollLocked = "true"; }
    return () => {
      if (--locks === 0) { body.style.overflow = saved; delete body.dataset.scrollLocked; }
    };
  }, [active]);
}
