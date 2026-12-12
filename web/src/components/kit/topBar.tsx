"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

/** Where the phone top bar's ‹ back button goes (detail pages). */
export interface TopBarBack { href: string; label: string }
type Part = "title" | "back" | "action";
type Value = string | TopBarBack | ReactNode | null;
interface Claim { owner: object; title: string | null; back: TopBarBack | null; action: ReactNode }
interface TopBarCtx {
  claim: (owner: object, part: Part, v: Value) => void; title: string | null; back: TopBarBack | null; action: ReactNode;
}
const Ctx = createContext<TopBarCtx | null>(null);

/** Holds the phone top-bar title, back target and action. The app shell mounts it; screens set them with
 * useTopBarTitle / useTopBarBack / useTopBarAction (PageHeader does it for them). The most recently mounted claim wins;
 * unmounting gives the bar back. */
export function TopBarTitleProvider({ children }: { children: ReactNode }) {
  const [claims, setClaims] = useState<Claim[]>([]);
  // Stable: claimers depend on it in effects, so it must not change when the title does.
  const claim = useCallback((owner: object, part: Part, v: Value) => setClaims((cs) => {
    const at = cs.findIndex((c) => c.owner === owner);
    const prev: Claim = at >= 0 ? cs[at]! : { owner, title: null, back: null, action: null };
    const b = v as TopBarBack | null;
    const same = part === "title" ? prev.title === v : part === "action" ? prev.action === v
      : (prev.back === v || (prev.back && b && typeof b === "object" && prev.back.href === b.href && prev.back.label === b.label));
    if (at >= 0 && same) return cs;
    const next: Claim = part === "title" ? { ...prev, title: (v as string | null) || null }
      : part === "back" ? { ...prev, back: b ?? null } : { ...prev, action: (v as ReactNode) ?? null };
    const rest = cs.filter((c) => c.owner !== owner);
    return next.title || next.back || next.action ? [...rest, next] : rest;
  }), []);
  const value = useMemo<TopBarCtx>(() => {
    const latest = <K extends "title" | "back" | "action">(k: K) => [...claims].reverse().find((c) => c[k])?.[k] ?? null;
    return { title: latest("title"), back: latest("back"), action: latest("action"), claim };
  }, [claims, claim]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

function useClaim(part: Part, v: Value, actionKey?: string): void {
  const ctx = useContext(Ctx);
  const [owner] = useState(() => ({}));
  const claim = ctx?.claim;
  // An action is a fresh node on every render; keying it by identity would re-claim on every render of the claimer,
  // which re-renders through this context: so the bar takes a new node only when its key (or presence) changes.
  const key = part === "action" ? (v ? actionKey ?? "action" : null)
    : v && typeof v === "object" && "href" in v ? `${v.href}\u0000${v.label}` : v;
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

/** Puts one action (an IconButton or IconLink, 44x44) at the right of the phone top bar while mounted, in place of the
 * search button: a full-screen editor's Save, a detail page's overflow "More". The bar takes the node when the action
 * appears and again whenever `key` changes, not on every render: pass a new key when its label or state changes, and
 * let a handler that needs the latest form state read it through a ref. PageHeader's `topBarAction` prop calls it. */
export function useTopBarAction(action: ReactNode, key?: string): void { useClaim("action", action ?? null, key); }

/** The current claimed title (the shell reads it; null when no screen set one). */
export function useTopBarTitleValue(): string | null {
  return useContext(Ctx)?.title ?? null;
}
/** The current back target (null: show the menu button). */
export function useTopBarBackValue(): TopBarBack | null {
  return useContext(Ctx)?.back ?? null;
}
/** The current top-bar action (null: the search button). */
export function useTopBarActionValue(): ReactNode {
  return useContext(Ctx)?.action ?? null;
}
