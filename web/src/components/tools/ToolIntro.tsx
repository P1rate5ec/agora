"use client";
// The words a member sees the first time they open a tool: what it is and when to use it. The app shell provides them
// for the page on screen, PageHeader shows them under the title (in place of its one-line description), and "Got it"
// puts them away on this device. "What is this?" at the foot of the page brings them back.
import Link from "next/link";
import { createContext, useContext, useEffect, useMemo, type ReactNode } from "react";
import { Glyph } from "@/components/Glyph";
import { ROUTE_GLYPHS } from "@/lib/glyphs";
import { ANNOUNCED, markMet, markOpened, meetAgain, useToolMemory } from "@/lib/newTools";
import { TOOL_INTROS, toolHelp, toolRoot } from "@/lib/toolIntros";

interface IntroState { slug: string; open: boolean }
const Ctx = createContext<IntroState | null>(null);
export const useToolIntro = () => useContext(Ctx);
const nameOf = (slug: string) => ANNOUNCED.find((t) => t.slug === slug)?.label ?? "this";

/** `ready`: the page is the tool itself, not a placeholder or "not available yet". */
export function ToolIntroProvider({ pathname, ready, children }: { pathname: string; ready: boolean; children: ReactNode }) {
  const memory = useToolMemory();
  const slug = ready ? toolRoot(pathname) : null;
  const open = !!slug && !memory?.met.includes(slug);
  const value = useMemo(() => (slug ? { slug, open } : null), [slug, open]);
  useEffect(() => { if (slug) markOpened(slug); }, [slug]);
  return (
    <Ctx.Provider value={value}>
      {children}
      {value && !value.open && (
        <p className="tool-about">
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => { meetAgain(value.slug); window.scrollTo({ top: 0 }); }}>
            <Glyph k="help" /> What is {nameOf(value.slug)}?
          </button>
        </p>
      )}
    </Ctx.Provider>
  );
}

/** Rendered by PageHeader. */
export function ToolIntroCard({ slug }: { slug: string }) {
  const intro = TOOL_INTROS[slug];
  if (!intro) return null;
  const help = toolHelp(slug);
  return (
    <aside className="tool-intro" aria-label={`About ${nameOf(slug)}`}>
      <Glyph k={ROUTE_GLYPHS[`/${slug}`] ?? "tool"} size="lg" className="tool-intro-glyph" />
      <div className="tool-intro-text">
        <p className="tool-intro-what">{intro.what}</p>
        <p className="tool-intro-when"><span>Good when</span> {intro.when}</p>
      </div>
      <div className="tool-intro-acts">
        <button type="button" className="btn btn-sm" onClick={() => markMet(slug)}>Got it</button>
        {help && <Link href={help} className="tool-intro-help">Common questions</Link>}
      </div>
    </aside>
  );
}
