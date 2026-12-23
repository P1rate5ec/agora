"use client";
import { useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

/** True when motion should be skipped: the member chose "reduce" (<html data-motion>), or the device asks for it and
 * the member did not choose "allow". Mirrors the CSS rule at the end of globals.css. */
export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  const pref = document.documentElement.getAttribute("data-motion");
  if (pref === "reduce") return true;
  if (pref === "allow") return false;
  return typeof window.matchMedia === "function" && window.matchMedia(QUERY).matches;
}

function subscribe(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const mq = typeof window.matchMedia === "function" ? window.matchMedia(QUERY) : null;
  mq?.addEventListener?.("change", cb);
  const mo = typeof MutationObserver === "function" ? new MutationObserver(cb) : null;
  mo?.observe(document.documentElement, { attributes: true, attributeFilter: ["data-motion"] });
  return () => { mq?.removeEventListener?.("change", cb); mo?.disconnect(); };
}

/** React hook form of prefersReducedMotion(); updates when the device setting or the member's choice changes. */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, prefersReducedMotion, () => false);
}

/** Plays the one-shot "pop" (like / save confirmation) on an element: adds .kit-pop until the animation ends.
 * Does nothing under reduced motion. Returns true when it played. */
export function pop(el: Element | null | undefined): boolean {
  if (!el || prefersReducedMotion()) return false;
  el.classList.remove("kit-pop");
  void (el as HTMLElement).offsetWidth; // restart the animation when tapped again quickly
  el.classList.add("kit-pop");
  el.addEventListener("animationend", () => el.classList.remove("kit-pop"), { once: true });
  return true;
}

/** Fades and lifts an element in (page / route enter, 200ms). Skipped under reduced motion and where the Web
 * Animations API is missing. Returns true when it played. */
export function fadeIn(el: HTMLElement | null | undefined): boolean {
  if (!el || prefersReducedMotion() || typeof el.animate !== "function") return false;
  el.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
    { duration: 200, easing: "cubic-bezier(0.2, 0, 0, 1)" });
  return true;
}

/** True when an exit animation can play: motion is not reduced and the Web Animations API exists (every supported
 * browser; not jsdom, so unit tests see overlays and toasts leave at once). Sheets and toasts check it before they
 * keep a closing copy on screen. */
export function canAnimate(): boolean {
  return typeof window !== "undefined" && typeof Element !== "undefined" && typeof Element.prototype.animate === "function"
    && !prefersReducedMotion();
}

/** Exit length for sheets, dialogs and toasts (enter is 250ms; leaving is quicker, as it should feel). */
export const EXIT_MS = 180;
