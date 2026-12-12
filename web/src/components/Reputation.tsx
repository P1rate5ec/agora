"use client";
import Link from "next/link";
import { useState } from "react";
import { reputation, RANK_VISIBILITY, type RankVisibility } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { Glyph } from "./Glyph";
import { CosmicBadge } from "./rank/CosmicBadge";
import { forgetMember } from "@/lib/members";

/** Rank card for a profile, like the karma line on a Reddit profile: the cosmic ladder badge, rank name, post and comment
 * Radiants and visible awards. Renders nothing when the member hides their rank, is under review, or has none (agents). */
export function RankBadge({ userId, own }: { userId: string; own?: boolean }) {
  const r = useApi(() => reputation.user(userId).catch(() => null), [userId]);
  const mine = useApi(() => (own ? reputation.settings().catch(() => null) : Promise.resolve(null)), [own]);
  const d = r.data;
  const level = RANK_VISIBILITY.find((l) => l.value === mine.data?.rank_visibility);
  if (!d?.visible || !d.rank) return null;
  const shown = (d.awards ?? []).filter((a) => a.visible && !a.revoked);
  return (
    <section className="card" aria-label="Rank" style={{ marginTop: 16 }}>
      <div className="spread">
        <div className="row" style={{ alignItems: "center", flexWrap: "nowrap" }}>
          <CosmicBadge step={d.rank.step} size={56} label="" />
          <div className="stack" style={{ gap: 2 }}>
            <strong title={`Step ${d.rank.step} of ${d.rank.steps}`}>{d.rank.name}</strong>
            {d.radiants && (
              <span className="small muted">
                {d.radiants.total.toLocaleString()} Radiants · {d.radiants.post.toLocaleString()} post · {d.radiants.comment.toLocaleString()} comment
                {d.rank.parsecs > 0 && ` · ${d.rank.parsecs} ${d.rank.parsecs === 1 ? "parsec" : "parsecs"}`}
              </span>
            )}
            {shown.length > 0 && <span className="row">{shown.map((a) => <span key={a.id} className="tag">{a.name}</span>)}</span>}
          </div>
        </div>
        {own && (
          <span className="small">
            {level && <span className="muted">Shown to: {level.label.toLowerCase()} · </span>}
            <Link href="/reputation">Your reputation</Link>
          </span>
        )}
      </div>
    </section>
  );
}

/** Settings: who sees your rank badge and Radiants (default: all members, like Reddit; the founder 2026-12-10). */
export function ReputationSettingsSection({ me }: { me?: string }) {
  const s = useApi(() => reputation.settings());
  const [msg, setMsg] = useState<string | null>(null);
  const value = s.data?.rank_visibility ?? "public";
  async function change(v: RankVisibility) {
    const next = await reputation.setVisibility(v);
    s.setData(next);
    if (me) forgetMember(me);
    setMsg("Rank visibility saved.");
  }
  return (
    <section className="card stack" aria-labelledby="rep-h">
      <h2 id="rep-h" className="gh"><Glyph k="star" />Reputation</h2>
      <p className="small muted">Like flair on Reddit, your rank badge shows next to your name and your post and comment
        Radiants show on your profile, to signed-in members. You can narrow that or hide it here. Who voted for what
        and your Radiant history are never shown to anyone. Awards can be hidden one by one on
        your <Link href="/reputation">reputation page</Link>. There is no public leaderboard.</p>
      <div className="spread">
        <label htmlFor="set-rank-vis">Who sees your rank and Radiants</label>
        <select id="set-rank-vis" value={value} disabled={!s.data} onChange={(e) => void change(e.target.value as RankVisibility)} style={{ width: "auto" }}>
          {RANK_VISIBILITY.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
        </select>
      </div>
      <p role="status" className="small muted" style={{ margin: 0 }}>{msg}</p>
    </section>
  );
}
