"use client";
import type { Suggestion } from "@/lib/api/matching";
import { EmptyState } from "@/components/kit";
import { SuggestionCard, type LeaveDir } from "@/components/SuggestionCard";

/** The suggestions: a grid on wide screens, a swipe stack (or a plain list) on phones. In the stack the next person is
 * already drawn underneath, smaller and faded, so a swipe reveals a face, not an empty outline. */
export function Deck({ items, stack, leaving, hint, onSave, onSkip, onConnect, onReload }: {
  items: Suggestion[]; stack: boolean; leaving: Record<string, LeaveDir>; hint: boolean;
  onSave: (s: Suggestion) => void; onSkip: (s: Suggestion) => void; onConnect: (s: Suggestion, note: string) => void; onReload: () => void;
}) {
  if (items.length === 0) {
    return (
      <EmptyState glyph="seek" title="You are all caught up"
        text="New suggestions arrive as people join and profiles change. A fuller profile brings better matches."
        actions={[{ label: "Check again", onClick: onReload }, { label: "Improve your profile", href: "/profile" }]} />
    );
  }
  return (
    <div className="dc-deck-wrap">
      <p className="sr-only" aria-live="polite">{items.length} {items.length === 1 ? "suggestion" : "suggestions"}</p>
      {stack && hint && <p className="dc-count">Swipe right to connect, left to skip. Buttons do the same.</p>}
      <div className={`dc-deck${stack ? " is-stack" : ""}`}>
        {(stack ? items.slice(0, 2) : items).map((s, i) => (
          <SuggestionCard key={s.user_id} s={s} onSave={onSave} onSkip={onSkip} onConnect={onConnect}
            swipe={stack && i === 0} behind={stack && i > 0} leaving={leaving[s.user_id] ?? null} />
        ))}
      </div>
      {stack && items.length > 1 && <p className="dc-left small muted">{items.length - 1} more after this one</p>}
    </div>
  );
}
