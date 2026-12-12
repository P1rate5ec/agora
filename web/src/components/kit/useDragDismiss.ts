"use client";
import { useRef, useState, type PointerEvent as RPointerEvent } from "react";

export type DragDirection = "down" | "left" | "right";

/** Follows a finger (or mouse) dragging an element in one direction and dismisses past a threshold or a flick.
 * Spread `handlers` on the drag area; apply `offset` (px, >= 0 in the drag direction) as a transform while dragging.
 * Taps and drags the other way pass through untouched, so links and buttons inside keep working. */
export function useDragDismiss({ direction, onDismiss, threshold = 80, disabled = false }: {
  direction: DragDirection; onDismiss: () => void; threshold?: number; disabled?: boolean;
}) {
  const start = useRef<{ x: number; y: number; t: number; id: number; locked: boolean | null } | null>(null);
  const [offset, setOffset] = useState(0);
  const along = (dx: number, dy: number) => (direction === "down" ? dy : direction === "left" ? -dx : dx);
  const across = (dx: number, dy: number) => (direction === "down" ? dx : dy);

  const onPointerDown = (e: RPointerEvent<HTMLElement>) => {
    if (disabled || (e.pointerType === "mouse" && e.button !== 0)) return;
    start.current = { x: e.clientX, y: e.clientY, t: e.timeStamp, id: e.pointerId, locked: null };
  };
  const onPointerMove = (e: RPointerEvent<HTMLElement>) => {
    const s = start.current;
    if (!s || s.id !== e.pointerId) return;
    const dx = e.clientX - s.x, dy = e.clientY - s.y;
    if (s.locked === null) {
      if (Math.abs(dx) < 6 && Math.abs(dy) < 6) return;
      // Decide once: a drag mostly along our axis and in our direction is ours; anything else is a scroll.
      s.locked = along(dx, dy) > 0 && Math.abs(along(dx, dy)) > Math.abs(across(dx, dy));
      if (s.locked) e.currentTarget.setPointerCapture?.(e.pointerId);
    }
    if (s.locked) setOffset(Math.max(0, along(dx, dy)));
  };
  const end = (e: RPointerEvent<HTMLElement>, cancelled = false) => {
    const s = start.current;
    start.current = null;
    if (!s || !s.locked) { setOffset(0); return; }
    const d = along(e.clientX - s.x, e.clientY - s.y);
    const v = d / Math.max(1, e.timeStamp - s.t); // px per ms
    setOffset(0);
    if (!cancelled && (d > threshold || (d > 24 && v > 0.5))) onDismiss();
  };
  return {
    offset,
    dragging: offset > 0,
    handlers: {
      onPointerDown, onPointerMove,
      onPointerUp: (e: RPointerEvent<HTMLElement>) => end(e),
      onPointerCancel: (e: RPointerEvent<HTMLElement>) => end(e, true),
    },
  };
}
