"use client";
import { useState, type ReactNode } from "react";
import Link from "next/link";
import { MAIN_NAV, TOOL_NAV } from "@/lib/nav";
import { GROUP_GLYPHS, ROUTE_GLYPHS, glyphForPath, statusGlyph, type GlyphName } from "@/lib/glyphs";
import { Glyph } from "./Glyph";
import { EmptyState as KitEmpty, ErrorState, type StateAction } from "./kit/States";
import { Skeleton, reveal, type SkeletonVariant } from "./kit/Skeleton";
import { useTopBarAction, useTopBarBack, useTopBarTitle, type TopBarBack } from "./kit/topBar";
import { ToolIntroCard, useToolIntro } from "./tools/ToolIntro";
import { toneOf } from "./kit/Now";
import { formatDate } from "@/lib/format";

export function Tags({ items, label }: { items: string[]; label: string }) {
  if (!items.length) return null;
  return (
    <ul className="row" aria-label={label} style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {items.map((t) => (
        <li key={t} className="tag">{t}</li>
      ))}
    </ul>
  );
}

export const MOTTO = "アイデアの自由市場";
export const MOTTO_EN = "The free market of ideas";

export interface Section { n: string; label: string; glyph?: GlyphName }

/** The nav section a path belongs to: a numbered main tab, or a tools group (glyphs from lib/glyphs.ts). */
export function sectionFor(pathname: string, title?: string): Section | null {
  const under = (href: string) => pathname === href || pathname.startsWith(`${href}/`);
  let i = title ? MAIN_NAV.findIndex((n) => n.label === title) : -1;
  if (i < 0) i = MAIN_NAV.findIndex((n) => under(n.href));
  if (i >= 0) {
    const n = MAIN_NAV[i]!;
    return { n: String(i + 1).padStart(2, "0"), label: n.label, glyph: ROUTE_GLYPHS[n.href] };
  }
  if (under("/tools")) return { n: "·", label: "All tools", glyph: ROUTE_GLYPHS["/tools"] };
  const g = TOOL_NAV.find((t) => t.items.some((it) => under(it.href)));
  return g ? { n: "·", label: g.group, glyph: glyphForPath(pathname) ?? GROUP_GLYPHS[g.group] } : null;
}

/** Page header (design rule S1). Desktop: one H1 (<= 40px), an optional one-line subtitle, actions at the right; no
 * breadcrumb and no numbered eyebrow, so content starts by y=180. Phones (<= 860px): the top app bar carries the title
 * (`topBarTitle` when the bar needs a shorter one) and the h1 stays for screen readers; actions stay as one row.
 * `showTitleOnPhone` / `showSubtitleOnPhone` keep them visible (small) where the words matter, e.g. a question's title.
 * `back` (detail pages): a ‹ back button replaces the menu button in the phone top bar, and a quiet "‹ Label" link
 * sits at the left of the desktop top bar. */
export function PageHeader({ title, subtitle, actions, topBarTitle, showTitleOnPhone = false, showSubtitleOnPhone = false, back, topBarAction, topBarActionKey }: {
  title: string; subtitle?: string; actions?: ReactNode; topBarTitle?: string; showTitleOnPhone?: boolean; showSubtitleOnPhone?: boolean;
  back?: TopBarBack;
  /** One icon action for the right of the phone top bar (in place of search); see useTopBarAction. */
  topBarAction?: ReactNode; topBarActionKey?: string;
}) {
  useTopBarTitle(topBarTitle ?? title);
  useTopBarBack(back);
  useTopBarAction(topBarAction ?? null, topBarActionKey);
  // A tool's front page: the first-visit card says what the one-line description says, only better, so never both.
  // A page with a way back is one item, even when only the query (?room=...) tells it from the front page.
  const intro = useToolIntro();
  const tool = back ? null : intro;
  const cls = `page-header${showTitleOnPhone ? " keep-title" : ""}${showSubtitleOnPhone && !tool ? " keep-lead" : ""}`;
  return (
    <>
    <header className={cls}>
      <div className="page-head">
        <div className="page-titles">
          <h1>{title}</h1>
          {subtitle && !tool?.open && <p className="lead">{subtitle}</p>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
      </div>
    </header>
    {tool?.open && <ToolIntroCard slug={tool.slug} />}
    </>
  );
}

/** Empty state: a large faint icon (empty, unless the caller picks one), an optional title, a short line of
 * text and up to two actions (redesign 5.1). The kit's EmptyState (components/kit) with the old prop names. */
export function EmptyState({ text = "Nothing here yet.", k = "empty", title, actions, compact, children }: {
  text?: string; k?: GlyphName; title?: ReactNode; actions?: StateAction[]; compact?: boolean; children?: ReactNode;
}) {
  return <KitEmpty glyph={k} title={title} text={text} actions={actions} compact={compact}>{children}</KitEmpty>;
}

/** A status chip with a small glyph prefix when the status is a known word (pending, accepted, declined...). */
export function StatusTag({ status, label }: { status: string; label?: string }) {
  const tone = toneOf(status, label);
  // The glyph for "open" is a padlock: right for a file, wrong for "Open to labs". The word says it.
  const k = ["open", "active"].includes(status.toLowerCase()) ? undefined : statusGlyph(status);
  const words = status.replace(/_/g, " ");
  return <span className={`tag tag-status state-${tone}`}>{k && <Glyph k={k} size="sm" />}{label ?? words.charAt(0).toUpperCase() + words.slice(1)}</span>;
}

/** Ryoku-style feature row: columns split by hairline verticals, each led by an icon, a heading, then dim text. */
export function GlyphColumns({ items, label }: { items: { k: GlyphName; title: ReactNode; body?: ReactNode; href?: string }[]; label?: string }) {
  return (
    <ul className="gcols" aria-label={label}>
      {items.map((it, i) => (
        <li key={i} className="gcol">
          <Glyph k={it.k} size="lg" className="gcol-glyph" />
          <h3 className="gcol-title">{it.href ? <Link href={it.href}>{it.title}</Link> : it.title}</h3>
          {it.body && <p className="gcol-body">{it.body}</p>}
        </li>
      ))}
    </ul>
  );
}

/** Loading / error / empty wrapper for API-backed sections. Loading shows a skeleton (`skeleton` picks the shape,
 * `skeletonCount` how many); errors show a retry when the state can reload (Kimi UI gate 6); `emptyState` replaces
 * the default empty message. Content that replaces the skeleton fades in (kit `reveal`); cached data shows at once. */
export function Async<T>({ state, empty, emptyState, skeleton = "card", skeletonCount = 2, children }: {
  state: { data: T | undefined; error: string | null; loading: boolean; reload?: () => void };
  empty?: (d: T) => boolean;
  emptyState?: ReactNode;
  skeleton?: SkeletonVariant;
  skeletonCount?: number;
  children: (d: T) => ReactNode;
}) {
  const waiting = state.loading || state.data === undefined;
  const [sawSkeleton, setSawSkeleton] = useState(false);
  if (waiting && !state.error && !sawSkeleton) setSawSkeleton(true);
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} compact />;
  if (waiting || state.data === undefined) return <Skeleton variant={skeleton} count={skeletonCount} />;
  if (empty?.(state.data)) return <>{emptyState ?? <EmptyState />}</>;
  const out = children(state.data);
  return <>{sawSkeleton ? reveal(out) : out}</>;
}

export function AiLabel() {
  return <span className="tag tag-ai" title="This is an AI agent, not a person">AI</span>;
}

/** Short list date ("now", "5m", "3h", "6d", "Dec 5", "Dec 5, 2025"): the shared formatter (lib/format, S15). */
export function timeAgo(iso: string, now = Date.now()): string { return formatDate(iso, { now }); }
