"use client";
import { useRef, useState, type ReactNode, type TouchEvent } from "react";
import { prefersReducedMotion } from "./motion";

const THRESHOLD = 64;
const MAX = 96;

/** Pull down at the top of the page to reload (touch only; redesign 4.3). The pull is damped, the indicator turns once
 * the threshold is passed, and it spins until `onRefresh` settles. Mouse and keyboard users need another way to
 * reload (a refresh button), which the screen provides. */
export function PullToRefresh({ onRefresh, children, refreshingLabel = "Refreshing", disabled = false }: {
  onRefresh: () => unknown | Promise<unknown>; children: ReactNode; refreshingLabel?: string; disabled?: boolean;
}) {
  const start = useRef<{ y: number; x: number } | null>(null);
  const [pull, setPull] = useState(0);
  const [busy, setBusy] = useState(false);

  const atTop = () => (document.scrollingElement?.scrollTop ?? window.scrollY) <= 0;
  const onTouchStart = (e: TouchEvent) => {
    if (disabled || busy || !atTop() || e.touches.length !== 1) return;
    start.current = { y: e.touches[0]!.clientY, x: e.touches[0]!.clientX };
  };
  const onTouchMove = (e: TouchEvent) => {
    const s = start.current;
    if (!s) return;
    const dy = e.touches[0]!.clientY - s.y, dx = e.touches[0]!.clientX - s.x;
    if (dy <= 0 || Math.abs(dx) > dy) { if (pull) setPull(0); return; }
    setPull(Math.min(MAX, dy * 0.5));
  };
  const onTouchEnd = async () => {
    const pulled = pull;
    start.current = null;
    if (pulled < THRESHOLD) { setPull(0); return; }
    setBusy(true);
    setPull(THRESHOLD * 0.75);
    try { await onRefresh(); } finally { setBusy(false); setPull(0); }
  };

  const ready = pull >= THRESHOLD || busy;
  const reduced = prefersReducedMotion();
  return (
    <div className="kit-ptr" onTouchStart={onTouchStart} onTouchMove={onTouchMove} onTouchEnd={onTouchEnd} onTouchCancel={() => { start.current = null; setPull(0); }}
      data-pulling={pull > 0 ? "true" : undefined} data-busy={busy ? "true" : undefined}>
      <div className="kit-ptr-indicator" aria-hidden="true" style={{ height: pull, opacity: Math.min(1, pull / THRESHOLD) }}>
        <span className={`kit-ptr-spinner${busy ? " is-spinning" : ""}${ready ? " is-ready" : ""}`}
          style={busy || reduced ? undefined : { transform: `rotate(${pull * 3}deg)` }} />
      </div>
      <span className="sr-only" role="status">{busy ? refreshingLabel : ""}</span>
      <div className="kit-ptr-content"
        style={pull && !busy ? { transform: `translateY(${pull * 0.15}px)` } : undefined}>{children}</div>
    </div>
  );
}
