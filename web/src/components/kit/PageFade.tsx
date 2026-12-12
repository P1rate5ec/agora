"use client";
import { useEffect, useRef, type ReactNode } from "react";
import { fadeIn } from "./motion";

/** Fades and lifts its content in whenever `routeKey` changes (the app shell passes the pathname). Does not remount
 * the children, so page state survives; skipped under reduced motion. */
export function PageFade({ routeKey, children, className }: { routeKey: string; children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { fadeIn(ref.current); }, [routeKey]);
  return <div ref={ref} className={`kit-page${className ? ` ${className}` : ""}`}>{children}</div>;
}
