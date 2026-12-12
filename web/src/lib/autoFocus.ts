"use client";
/** Autofocus only where it helps: a device with a hovering, fine pointer (mouse or trackpad). On phones and tablets
 * focusing a field on arrival opens the on-screen keyboard over half the screen before the member chose to type
 * (design review D2), so there the field waits for a tap. */
import { useEffect, type RefObject } from "react";

export const AUTOFOCUS_QUERY = "(hover: hover) and (pointer: fine)";

export function canAutoFocus(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(AUTOFOCUS_QUERY).matches;
}

/** Focuses `ref` once on mount when `enabled` and the device can hover (see above). Use instead of `autoFocus`. */
export function useDesktopAutoFocus(ref: RefObject<HTMLElement | null>, enabled = true): void {
  useEffect(() => {
    if (enabled && canAutoFocus()) ref.current?.focus({ preventScroll: true });
    // Once, on arrival: later changes of `enabled` must not pull focus back.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
