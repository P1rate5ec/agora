"use client";
import Link from "next/link";
import type { CollisionState } from "@/lib/api/matching";
import { Avatar } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { usePhoneWidth } from "@/components/useDeferredCommit";

/** Collision of the Week: one opt-in weekly intro to someone in a distant field. A featured card with the sunset
 * accent; "Stop weekly intros" stays reachable as a quiet, labelled link at the foot of the card. */
export function CollisionCard({ st, busy, onToggle }: { st: CollisionState; busy: boolean; onToggle: (on: boolean) => void }) {
  const phone = usePhoneWidth();
  const c = st.collision;
  if (!c) {
    return (
      <section className="dc-cotw is-quiet" aria-labelledby="cotw">
        <div className="dc-cotw-text">
          <h2 id="cotw" className="dc-eyebrow"><Glyph k="bridge" size="sm" />Collision of the Week</h2>
          <p className="small muted">
            {st.opted_in
              ? "You are opted in. Your next intro to someone in a distant field arrives with the new week."
              : "One opt-in weekly intro to someone in a distant field whose work overlaps yours."}
          </p>
        </div>
        {st.opted_in
          ? <button type="button" className="dc-quiet" onClick={() => onToggle(false)} disabled={busy}>Stop weekly intros</button>
          : <button type="button" className="btn btn-sm" onClick={() => onToggle(true)} disabled={busy}>Opt in</button>}
      </section>
    );
  }
  const href = `/profile/${encodeURIComponent(c.user_id)}`;
  return (
    <section className="dc-cotw" aria-labelledby="cotw">
      <p className="dc-eyebrow"><Glyph k="bridge" size="sm" />Collision of the Week<span className="dc-week">This week</span></p>
      <div className="dc-cotw-body">
        <Avatar name={c.display_name} userId={c.user_id} size={phone ? "md" : "lg"} ring />
        <div className="dc-who">
          <h2 id="cotw" className="dc-name"><Link href={href}>{c.display_name}</Link></h2>
          <p className="dc-cotw-bridge">{c.bridge}</p>
        </div>
      </div>
      <div className="dc-cotw-foot">
        <Link href={href} className="btn btn-sm">View profile</Link>
        <button type="button" className="dc-quiet" onClick={() => onToggle(false)} disabled={busy}>Stop weekly intros</button>
      </div>
    </section>
  );
}
