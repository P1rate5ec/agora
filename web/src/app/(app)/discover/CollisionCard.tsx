"use client";
import Link from "next/link";
import { useState } from "react";
import type { CollisionState } from "@/lib/api/matching";
import { ActionItem, ActionSheet, Avatar, IconButton, MoreIcon } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

/** Collision of the Week: one opt-in weekly intro to someone in a distant field. A featured card with the sunset
 * accent. On short phones (320 x 640) it folds to a ~72px banner so a suggestion stays above the fold. "Stop weekly
 * intros" stays one tap away in the card's "More" sheet (with undo after). */
export function CollisionCard({ st, busy, onToggle }: { st: CollisionState; busy: boolean; onToggle: (on: boolean) => void }) {
  const [more, setMore] = useState(false);
  const c = st.collision;
  if (!c) {
    return (
      <section className="dc-cotw is-quiet" aria-labelledby="cotw">
        <div className="dc-cotw-text">
          <h2 id="cotw" className="dc-eyebrow"><Glyph k="bridge" size="sm" />Collision of the week</h2>
          <p className="small muted">
            {st.opted_in
              ? "You are opted in. Your next intro to someone in a distant field arrives with the new week."
              : "One opt-in weekly intro to someone in a distant field whose work overlaps yours."}
          </p>
        </div>
        {st.opted_in
          ? <button type="button" className="btn btn-ghost btn-sm" onClick={() => onToggle(false)} disabled={busy}>Stop weekly intros</button>
          : <button type="button" className="btn btn-sm" onClick={() => onToggle(true)} disabled={busy}>Opt in</button>}
      </section>
    );
  }
  const href = `/profile/${encodeURIComponent(c.user_id)}`;
  return (
    <section className="dc-cotw" aria-labelledby="cotw">
      <p className="dc-eyebrow dc-cotw-eyebrow"><Glyph k="bridge" size="sm" /><span className="dc-eyebrow-text">Collision of the week</span></p>
      <IconButton label="More about weekly intros" icon={MoreIcon} className="dc-cotw-more" aria-haspopup="dialog" onClick={() => setMore(true)} />
      <div className="dc-cotw-avatar"><Avatar name={c.display_name} userId={c.user_id} size="lg" ring /></div>
      <div className="dc-cotw-who">
        <h2 id="cotw" className="dc-name"><Link href={href} className="dc-stretch">{c.display_name}</Link></h2>
        <p className="dc-cotw-bridge">{c.bridge}</p>
      </div>
      <div className="dc-cotw-foot">
        <Link href={href} className="btn btn-sm">View profile</Link>
      </div>
      <ActionSheet open={more} onClose={() => setMore(false)} title="Collision of the week"
        description="One intro a week to someone in a distant field. Only you see it.">
        <ActionItem glyph="person" href={href}>View {c.display_name}&apos;s profile</ActionItem>
        <ActionItem glyph="quiet" disabled={busy} onClick={() => { setMore(false); onToggle(false); }}>Stop weekly intros</ActionItem>
      </ActionSheet>
    </section>
  );
}
