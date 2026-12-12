"use client";
import Link from "next/link";
import type { Suggestion } from "@/lib/api/matching";
import type { ApiState } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Avatar, EmptyState, IconButton, SectionHeading } from "@/components/kit";

/** People saved for later. `extra` are fresh saves shown before the list reloads; `removed` are rows taken out (undo
 * puts them back). The whole row opens the profile; the trailing button removes the save. */
export function SavedList({ saved, extra, removed, onRemove }: {
  saved: ApiState<Suggestion[]>; extra: Suggestion[]; removed: ReadonlySet<string>; onRemove: (s: Suggestion) => void;
}) {
  const visible = (d: Suggestion[]) => {
    const seen = new Set(d.map((s) => s.user_id));
    return [...extra.filter((s) => !seen.has(s.user_id)), ...d].filter((s) => !removed.has(s.user_id));
  };
  return (
    <section className="dc-saved" aria-labelledby="saved-h">
      <SectionHeading glyph="shelf" id="saved-h">Saved for later</SectionHeading>
      <Async state={saved} skeleton="row" skeletonCount={2}
        empty={(d) => visible(d).length === 0}
        emptyState={<EmptyState compact glyph="shelf" title="Nobody saved yet" text="Tap Save on a suggestion to keep it here for later." />}>
        {(items) => (
          <ul className="dc-saved-list">
            {visible(items).map((s) => (
              <li key={s.user_id} className="dc-saved-row">
                <Avatar name={s.display_name} userId={s.user_id} size="md" />
                <div className="dc-saved-text">
                  <Link href={`/profile/${encodeURIComponent(s.user_id)}`} className="dc-saved-name">{s.display_name}</Link>
                  {s.headline && <span className="small muted dc-saved-headline">{s.headline}</span>}
                  {s.why && <span className="small dc-saved-why">{s.why}</span>}
                </div>
                <IconButton label={`Remove ${s.display_name} from saved`} icon="forget" className="dc-saved-remove" onClick={() => onRemove(s)} />
              </li>
            ))}
          </ul>
        )}
      </Async>
    </section>
  );
}
