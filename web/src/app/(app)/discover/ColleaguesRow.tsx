"use client";
import Link from "next/link";
import type { Suggestion } from "@/lib/api/matching";
import type { ApiState } from "@/lib/useApi";
import { Avatar, SectionHeading } from "@/components/kit";

/** People the member has already published with and is not yet connected to (GET /matching/colleagues). They are
 * kept out of the suggestions, which are for new contacts. The section is optional: it shows nothing while it
 * loads, when it fails, and when the list is empty (most members; always, unless the network ranker is on). */
export function ColleaguesRow({ state }: { state: ApiState<Suggestion[]> }) {
  const items = state.data ?? [];
  if (state.error || items.length === 0) return null;
  return (
    <section className="dc-saved" aria-labelledby="colleagues-h">
      <SectionHeading glyph="cooperate" id="colleagues-h">People you already publish with</SectionHeading>
      <p className="small muted dc-colleagues-note">On Agora and not yet connected to you. Open a profile to connect.</p>
      <ul className="dc-saved-list">
        {items.map((s) => (
          <li key={s.user_id} className="dc-saved-row">
            <Avatar name={s.display_name} userId={s.user_id} size="md" />
            <div className="dc-saved-text">
              <Link href={`/profile/${encodeURIComponent(s.user_id)}`} className="dc-saved-name">{s.display_name}</Link>
              {s.headline && <span className="small muted dc-saved-headline">{s.headline}</span>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
