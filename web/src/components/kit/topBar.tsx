"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

interface TopBarCtx { claim: (owner: object, title: string | null) => void; title: string | null }
const Ctx = createContext<TopBarCtx | null>(null);

/** Holds the phone top-bar title. The app shell mounts it; screens set the title with useTopBarTitle (PageHeader does
 * it for them). The most recently mounted claim wins; unmounting gives the bar back to the previous one. */
export function TopBarTitleProvider({ children }: { children: ReactNode }) {
  const [claims, setClaims] = useState<{ owner: object; title: string }[]>([]);
  // Stable: claimers depend on it in effects, so it must not change when the title does.
  const claim = useCallback((owner: object, title: string | null) => setClaims((cs) => {
    const at = cs.findIndex((c) => c.owner === owner);
    if (at >= 0 && cs[at]!.title === title) return cs;
    const rest = cs.filter((c) => c.owner !== owner);
    return title ? [...rest, { owner, title }] : rest;
  }), []);
  const value = useMemo<TopBarCtx>(() => ({ title: claims.length ? claims[claims.length - 1]!.title : null, claim }), [claims, claim]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Sets the phone top-bar title while the calling component is mounted. A no-op outside the app shell (tests). */
export function useTopBarTitle(title: string | null | undefined): void {
  const ctx = useContext(Ctx);
  const [owner] = useState(() => ({}));
  const claim = ctx?.claim;
  useEffect(() => {
    if (!claim) return;
    claim(owner, title || null);
  }, [claim, owner, title]);
  useEffect(() => () => claim?.(owner, null), [claim, owner]);
}

/** The current claimed title (the shell reads it; null when no screen set one). */
export function useTopBarTitleValue(): string | null {
  return useContext(Ctx)?.title ?? null;
}
