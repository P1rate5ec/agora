"use client";
import { profile } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { ActionItem, ActionList, SectionHeading } from "@/components/kit";

/** Before typing (N12): this visit's recent searches, a few searches from the member's own profile topics, and
 * places to browse. Nothing is stored: recents live in memory for this tab only. */
export function SearchStart({ recents, onPick, onClearRecents }: {
  recents: string[]; onPick: (q: string) => void; onClearRecents: () => void;
}) {
  const me = useQuery(["profile", "me"], () => profile.me());
  const own = me.data ? [...me.data.topics, ...me.data.methods, ...me.data.fields] : [];
  const seen = new Set(recents.map((r) => r.toLowerCase()));
  const ideas = own.filter((x) => x.trim().length >= 3 && !seen.has(x.toLowerCase()) && seen.add(x.toLowerCase())).slice(0, 6);
  return (
    <div className="sr-start">
      {recents.length > 0 && (
        <section aria-labelledby="sr-recent-h">
          <SectionHeading glyph="record" id="sr-recent-h"
            action={<button type="button" className="sr-seeall press" onClick={onClearRecents} aria-label="Clear recent searches">Clear</button>}>Recent</SectionHeading>
          <ul className="sr-chips" aria-label="Recent searches">
            {recents.map((r) => <li key={r}><button type="button" className="sr-chip press" onClick={() => onPick(r)}>{r}</button></li>)}
          </ul>
        </section>
      )}
      {ideas.length > 0 && (
        <section aria-labelledby="sr-ideas-h">
          <SectionHeading glyph="seek" id="sr-ideas-h">From your profile</SectionHeading>
          <ul className="sr-chips" aria-label="Search ideas from your profile">
            {ideas.map((r) => <li key={r}><button type="button" className="sr-chip press" onClick={() => onPick(r)}>{r}</button></li>)}
          </ul>
        </section>
      )}
      <section aria-labelledby="sr-browse-h">
        <SectionHeading glyph="view" id="sr-browse-h">Browse</SectionHeading>
        <ActionList label="Browse">
          <ActionItem glyph="seek" href="/discover">People who fit your work</ActionItem>
          <ActionItem glyph="group" href="/groups/explore">Public groups</ActionItem>
          <ActionItem glyph="question" href="/questions?sort=unanswered">Unanswered questions</ActionItem>
        </ActionList>
      </section>
    </div>
  );
}
