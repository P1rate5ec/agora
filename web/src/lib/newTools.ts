"use client";
/**
 * Which tools are new to this member on this device. The server says only what is on now (GET /v1/features), so the
 * browser remembers what was on before: the first look is the baseline (nothing is "new" to someone who has just
 * joined), and a tool that shows up later is new until it is opened or NEW_DAYS have passed. Kept in localStorage per
 * member; nothing is sent anywhere. The server's list always decides: a tool that is off is never mentioned.
 */
import { useEffect, useMemo, useSyncExternalStore } from "react";
import { FEATURES, type Feature } from "./features";
import { isEnabled, type FeatureSet } from "./release";
import { getSession } from "./auth/session";
import { useHiddenTools } from "./hiddenTools";
import { TOOL_INTROS } from "./toolIntros";

export const NEW_DAYS = 14;
const DAY = 86_400_000;
const KEY = "agora.tools.v1";

interface Memory {
  /** Module -> when this device first saw it on. 0: it was on at the first look. */
  first: Record<string, number>;
  /** Tools whose front page was opened after they appeared (the "New" marker goes). */
  opened: string[];
  /** Tools the "what's new" card was closed for. */
  told: string[];
  /** Tools whose first-visit words were closed. */
  met: string[];
}
const EMPTY: Memory = { first: {}, opened: [], told: [], met: [] };

/** One card in the app: a registry tool, or a destination that has its own nav entry. */
export interface ToolCard { slug: string; label: string; module: string }
/** Modules with their own place in the main navigation (lib/nav.ts) instead of the tools list. */
const DESTINATIONS: ToolCard[] = [
  { slug: "surveys", label: "Surveys & polls", module: "surveys" },
  { slug: "secure", label: "Secure messages", module: "securemsg" },
  { slug: "business", label: "Startups & business", module: "business" },
  { slug: "connect-ai", label: "Connect your AI", module: "byoagent" },
];
export const ANNOUNCED: ToolCard[] = [...FEATURES.map(({ slug, label, module }: Feature) => ({ slug, label, module })), ...DESTINATIONS];

/** Adds modules this device has not seen before. The first call ever is the baseline. Returns the same object when
 * nothing changed. A module that was off for a while keeps its first date: it is not announced twice. */
export function remember(m: Memory | null, set: FeatureSet, now = Date.now()): Memory {
  const baseline = !m || Object.keys(m.first).length === 0;
  const fresh = Object.keys(set.modules).filter((k) => !m || !(k in m.first));
  if (m && !fresh.length) return m;
  const first = { ...m?.first };
  for (const k of fresh) first[k] = baseline ? 0 : now;
  return { ...EMPTY, ...m, first };
}

/** Tools that are on, appeared after the baseline and less than NEW_DAYS ago, newest first. */
export function newTools(m: Memory | null, set: FeatureSet | undefined, now = Date.now()): ToolCard[] {
  if (!m || !set) return [];
  const at = (t: ToolCard) => m.first[t.module] ?? 0;
  return ANNOUNCED.filter((t) => isEnabled(set, t.module) && set.modules[t.module] !== "core" && at(t) > 0
    && now - at(t) < NEW_DAYS * DAY && !m.opened.includes(t.slug)).sort((a, b) => at(b) - at(a));
}

// ---- the store
const listeners = new Set<() => void>();
/** Used when the browser blocks storage: closing a card still works until the page is reloaded. */
const unsaved = new Map<string, string>();
const keyOf = () => `${KEY}.${getSession()?.userId ?? ""}`;
let cache: { key: string; raw: string | null; value: Memory | null } | null = null;

function read(): Memory | null {
  const key = keyOf();
  let raw: string | null = unsaved.get(key) ?? null;
  try { raw = window.localStorage.getItem(key) ?? raw; } catch { /* storage blocked: every visit is a first look */ }
  if (cache && cache.key === key && cache.raw === raw) return cache.value;
  let value: Memory | null = null;
  try {
    const v = raw ? (JSON.parse(raw) as Partial<Memory>) : null;
    if (v && typeof v === "object") value = { ...EMPTY, ...v };
  } catch { /* damaged: start again */ }
  cache = { key, raw, value };
  return value;
}
function write(next: Memory): void {
  const raw = JSON.stringify(next);
  try { window.localStorage.setItem(keyOf(), raw); } catch { unsaved.set(keyOf(), raw); }
  for (const f of listeners) f();
}
const change = (list: "opened" | "told" | "met", slugs: string[]) => {
  const m = read() ?? EMPTY;
  const add = slugs.filter((s) => !m[list].includes(s));
  if (add.length) write({ ...m, [list]: [...m[list], ...add] });
};
export const markOpened = (slug: string) => change("opened", [slug]);
export const markTold = (slugs: string[]) => change("told", slugs);
export const markMet = (slug: string) => change("met", [slug]);
export function meetAgain(slug: string): void {
  const m = read() ?? EMPTY;
  write({ ...m, met: m.met.filter((s) => s !== slug) });
}

function subscribe(f: () => void): () => void {
  listeners.add(f);
  return () => listeners.delete(f);
}
/** null while server rendering and before the first look. */
export function useToolMemory(): Memory | null {
  return useSyncExternalStore(subscribe, read, () => null);
}

/** Keeps the memory up to date with the server's list. The app shell calls it once. */
export function useRememberTools(set: FeatureSet | undefined): void {
  useEffect(() => {
    if (!set) return;
    const m = read();
    const next = remember(m, set);
    if (next !== m) write(next);
  }, [set]);
}
/** New tools for markers, and those not yet announced on Home. */
export function useNewTools(set: FeatureSet | undefined): { fresh: ToolCard[]; untold: ToolCard[] } {
  const m = useToolMemory();
  const hidden = useHiddenTools();
  return useMemo(() => {
    const fresh = hidden ? newTools(m, set).filter((t) => !hidden.includes(`/${t.slug}`)) : [];
    return { fresh, untold: fresh.filter((t) => !m?.told.includes(t.slug)) };
  }, [m, set, hidden]);
}
/** One line for lists: the first sentence of what the tool is. */
export const benefitOf = (slug: string): string => (TOOL_INTROS[slug]?.what ?? "").replace(/(\.)\s.*$/, "$1");
