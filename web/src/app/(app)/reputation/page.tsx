"use client";
import Link from "next/link";
import { reputation, RANK_VISIBILITY, type MyReputation } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { Awards, Breakdown, Ladder, RankHero, Recent } from "@/components/rank/RepParts";
import { Glyph } from "@/components/Glyph";
import "@/styles/reputation.css";

export default function ReputationPage() {
  const me = useApi(() => reputation.me());
  return (
    <div className="rep-page">
      <PageHeader title="Reputation"
        subtitle="Radiants come from other members' upvotes and awards. Nothing here is for sale, and there are no streaks." />
      <Async state={me} skeleton="card" skeletonCount={3}>
        {(d) => <Body d={d} onAward={(a) => me.setData({ ...d, awards: d.awards.map((x) => (x.id === a.id ? a : x)) })} />}
      </Async>
    </div>
  );
}

function Body({ d, onAward }: { d: MyReputation; onAward: (a: MyReputation["awards"][number]) => void }) {
  // Who sees the rank is a privacy setting (M53): it lives in Settings > Privacy; this row says where it is set.
  const level = RANK_VISIBILITY.find((l) => l.value === d.settings.rank_visibility);
  return (
    <div className="rep-body">
      <RankHero d={d} />
      <Link href="/settings/privacy" className="rep-vis press">
        <Glyph k="private" />
        <span className="rep-vis-text">
          <span>Who sees your rank</span>
          <span className="small muted">{level ? level.label : "Set in Settings"} · change it, or download your data, in Settings</span>
        </span>
        <span aria-hidden="true" className="rep-vis-chev">›</span>
      </Link>
      {d.radiants && <Breakdown b={d.radiants} />}
      <Recent items={d.recent} />
      <Awards awards={d.awards} left={d.peer_awards_left} onChange={onAward} />
      <Ladder step={d.rank.step} />
    </div>
  );
}
