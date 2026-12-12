"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

/** Where the phone top bar's ‹ back button goes (detail pages). */
export interface TopBarBack { href: string; label: string }
interface Claim { owner: object; title: string | null; back: TopBarBack | null }
interface TopBarCtx { claim: (owner: object, part: "title" | "back", v: string | TopBarBack | null) => void; title: string | null; back: TopBarBack | null }
const Ctx = createContext<TopBarCtx | null>(null);

/** Holds the phone top-bar title and back target. The app shell mounts it; screens set them with useTopBarTitle /
 * useTopBarBack (PageHeader does it for them). The most recently mounted claim wins; unmounting gives the bar back. */
export function TopBarTitleProvider({ children }: { children: ReactNode }) {
  const [claims, setClaims] = useState<Claim[]>([]);
  // Stable: claimers depend on it in effects, so it must not change when the title does.
  const claim = useCallback((owner: object, part: "title" | "back", v: string | TopBarBack | null) => setClaims((cs) => {
    const at = cs.findIndex((c) => c.owner === owner);
    const prev: Claim = at >= 0 ? cs[at]! : { owner, title: null, back: null };
    const same = part === "title" ? prev.title === v
      : (prev.back === v || (prev.back && v && typeof v === "object" && prev.back.href === v.href && prev.back.label === v.label));
    if (at >= 0 && same) return cs;
    const next: Claim = part === "title" ? { ...prev, title: (v as string | null) || null } : { ...prev, back: (v as TopBarBack | null) ?? null };
    const rest = cs.filter((c) => c.owner !== owner);
    return next.title || next.back ? [...rest, next] : rest;
  }), []);
  const value = useMemo<TopBarCtx>(() => {
    const title = [...claims].reverse().find((c) => c.title)?.title ?? null;
    const back = [...claims].reverse().find((c) => c.back)?.back ?? null;
    return { title, back, claim };
  }, [claims, claim]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

function useClaim(part: "title" | "back", v: string | TopBarBack | null): void {
  const ctx = useContext(Ctx);
  const [owner] = useState(() => ({}));
  const claim = ctx?.claim;
  const key = v && typeof v === "object" ? `${v.href}\u0000${v.label}` : v;
  useEffect(() => {
    if (!claim) return;
    claim(owner, part, v);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` stands for `v` (a fresh object each render)
  }, [claim, owner, part, key]);
  useEffect(() => () => claim?.(owner, part, null), [claim, owner, part]);
}

/** Sets the phone top-bar title while the calling component is mounted. A no-op outside the app shell (tests). */
export function useTopBarTitle(title: string | null | undefined): void { useClaim("title", title || null); }

/** Puts a ‹ back button (to `href`, named "Back to <label>") in the phone top bar instead of the menu button while
 * mounted. PageHeader's `back` prop calls it. */
export function useTopBarBack(back: TopBarBack | null | undefined): void { useClaim("back", back ?? null); }

/** The current claimed title (the shell reads it; null when no screen set one). */
export function useTopBarTitleValue(): string | null {
  return useContext(Ctx)?.title ?? null;
}
/** The current back target (null: show the menu button). */
export function useTopBarBackValue(): TopBarBack | null {
  return useContext(Ctx)?.back ?? null;
}
