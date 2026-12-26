"use client";
import { useEffect, useRef, type ReactNode } from "react";
import type { Suggestion } from "@/lib/api/matching";
import { Skeleton, SkeletonGroup, SkeletonShape } from "@/components/kit";
import { SuggestionCard, type LeaveDir } from "@/components/SuggestionCard";
import { EmptyDiscover } from "./EmptyDiscover";

/** Keeps the stack at the tallest height it has had, so a shorter next card never pulls the page up under the finger. */
function useHoldHeight(on: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!on || !el || typeof ResizeObserver === "undefined") return;
    let max = 0;
    const ro = new ResizeObserver(() => {
      const h = el.getBoundingClientRect().height;
      if (h > max + 0.5) { max = h; el.style.minHeight = `${Math.ceil(h)}px`; }
    });
    ro.observe(el);
    return () => { ro.disconnect(); el.style.minHeight = ""; };
  }, [on]);
  return ref;
}

/** The deck while it loads: the card's own frame and rhythm, so the first match lands where its outline was. */
export function DeckSkeleton({ count }: { count: number }) {
  return (
    <SkeletonGroup label="Loading suggestions" className="dc-deck-sk">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="dc-card">
          <div className="dc-head"><SkeletonShape variant="avatar" width={56} height={56} />
            <div className="kit-sk-lines"><SkeletonShape width="52%" height={18} /><SkeletonShape width="78%" /></div></div>
          <div className="kit-sk-lines"><SkeletonShape width="30%" height={10} /><SkeletonShape height={16} width="94%" /><SkeletonShape height={16} width="88%" /><SkeletonShape height={16} width="56%" /></div>
          <div className="dc-acts"><SkeletonShape variant="block" width={56} height={52} /><SkeletonShape variant="block" height={44} /><SkeletonShape variant="block" width={56} height={52} /></div>
        </div>
      ))}
    </SkeletonGroup>
  );
}

/** The suggestions, in the API's order (best match first): a grid on wide screens, a swipe stack (or a plain list) on
 * phones. In the stack the next person is already drawn underneath, smaller and faded, so a swipe reveals a face, not
 * an empty outline. `after` (the weekly intro) goes after the first card, or under the stack, never above the best
 * match. */
export function Deck({ items, stack, leaving, back, featured, after, hint, onSave, onSkip, onConnect, onReload, onRestored, settled }: {
  items: Suggestion[]; stack: boolean; leaving: Record<string, LeaveDir>; back?: ReadonlySet<string>; featured?: string;
  after?: ReactNode; hint: boolean;
  onSave: (s: Suggestion) => void; onSkip: (s: Suggestion) => void; onConnect: (s: Suggestion, note: string) => void; onReload: () => void;
  /** Every skip was undone from the empty list. */
  onRestored: () => void;
  /** No skip, save or request is on its way. */
  settled: boolean;
}) {
  const deckRef = useHoldHeight(stack && items.length > 0);
  if (items.length === 0) {
    return (
      <>
        {settled ? <EmptyDiscover onReload={onReload} onRestored={onRestored} /> : <Skeleton variant="row" count={2} />}
        {after}
      </>
    );
  }
  const shown = stack ? items.slice(0, 2) : items;
  return (
    <div className="dc-deck-wrap">
      <p className="sr-only" aria-live="polite">{items.length} {items.length === 1 ? "suggestion" : "suggestions"}</p>
      {stack && hint && <p className="dc-count">Swipe right to connect, left to skip. Buttons do the same.</p>}
      <div ref={deckRef} className={`dc-deck${stack ? " is-stack" : ""}`}>
        {shown.map((s, i) => (
          <DeckItem key={s.user_id} insert={!stack && i === 0 ? after : null}>
            <SuggestionCard s={s} onSave={onSave} onSkip={onSkip} onConnect={onConnect} featured={s.user_id === featured}
              swipe={stack && i === 0} behind={stack && i > 0} leaving={leaving[s.user_id] ?? null} back={!!back?.has(s.user_id)} />
          </DeckItem>
        ))}
      </div>
      {stack && items.length > 1 && <p className="dc-left small muted">{items.length - 1} more after this one</p>}
      {stack && after}
    </div>
  );
}

/** A card, and after it (first card only, list and grid) the weekly intro spanning the row. */
function DeckItem({ children, insert }: { children: ReactNode; insert: ReactNode }) {
  if (!insert) return <>{children}</>;
  return <>{children}<div className="dc-deck-insert">{insert}</div></>;
}
