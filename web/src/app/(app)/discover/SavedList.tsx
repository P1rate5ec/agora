"use client";
import Link from "next/link";
import type { Suggestion } from "@/lib/api/matching";
import type { ApiState } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Avatar, EmptyState } from "@/components/kit";

/** People saved for later. `extra` are saves still inside their undo window (shown at once, sent when it ends). */
export function SavedList({ saved, extra }: { saved: ApiState<Suggestion[]>; extra: Suggestion[] }) {
  return (
    <section className="dc-saved" aria-labelledby="saved-h">
      <h2 id="saved-h" className="dc-section-h">Saved for later</h2>
      <Async state={saved} skeleton="row" skeletonCount={2}
        empty={(d) => d.length === 0 && extra.length === 0}
        emptyState={<EmptyState compact glyph="shelf" text="Swipe right or tap Save on a suggestion to keep it here." />}>
        {(items) => {
          const seen = new Set(items.map((s) => s.user_id));
          const all = [...extra.filter((s) => !seen.has(s.user_id)), ...items];
          return (
            <ul className="dc-saved-list">
              {all.map((s) => (
                <li key={s.user_id} className="dc-saved-row">
                  <Avatar name={s.display_name} userId={s.user_id} size="md" />
                  <div className="dc-saved-text">
                    <Link href={`/profile/${encodeURIComponent(s.user_id)}`}>{s.display_name}</Link>
                    {s.headline && <span className="small muted">{s.headline}</span>}
                    {s.why && <span className="small muted dc-saved-why">{s.why}</span>}
                  </div>
                </li>
              ))}
            </ul>
          );
        }}
      </Async>
    </section>
  );
}
