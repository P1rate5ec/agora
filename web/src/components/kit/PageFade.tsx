"use client";
import { ViewTransition, useEffect, useState, type ReactNode } from "react";
import { fadeIn } from "./motion";

/** Cross-fades the content when `routeKey` changes (the app shell passes the pathname), with the browser's View
 * Transitions: the old screen fades out while the new one settles in, and the shell around it does not move. The
 * children are not remounted, so page state survives. Only a change of route animates: other React transitions inside a
 * screen (a search box, a tab) leave it alone. Browsers without view transitions get the short fade-in instead.
 * Timing and reduced motion: "Page transitions" in styles/kit.css; the page under it stays clickable all the time. */
export function PageFade({ routeKey, children, className }: { routeKey: string; children: ReactNode; className?: string }) {
  const [settled, setSettled] = useState(routeKey);
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const moving = settled !== routeKey;
  useEffect(() => {
    if (!moving) return;
    if (typeof document.startViewTransition !== "function") fadeIn(box);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the route has arrived: later updates do not animate
    setSettled(routeKey);
  }, [moving, routeKey, box]);
  return (
    <ViewTransition default="none" update={moving ? "page-swap" : "none"}>
      <div ref={setBox} className={`kit-page${className ? ` ${className}` : ""}`}>{children}</div>
    </ViewTransition>
  );
}
