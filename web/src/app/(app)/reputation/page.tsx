"use client";
import { reputation, type MyReputation } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { ReputationSettingsSection } from "@/components/Reputation";
import { Awards, Breakdown, Ladder, RankHero, Recent } from "@/components/rank/RepParts";

export default function ReputationPage() {
  const me = useApi(() => reputation.me());
  return (
    <div className="rep-page">
      <PageHeader title="Your reputation" topBarTitle="Reputation"
        subtitle="Radiants work like karma on Reddit: they come from other members' upvotes and awards. Nothing here is for sale, and there are no streaks." />
      <Async state={me} skeleton="card" skeletonCount={3}>
        {(d) => <Body d={d} onAward={(a) => me.setData({ ...d, awards: d.awards.map((x) => (x.id === a.id ? a : x)) })} />}
      </Async>
    </div>
  );
}

function Body({ d, onAward }: { d: MyReputation; onAward: (a: MyReputation["awards"][number]) => void }) {
  return (
    <div className="rep-body">
      <RankHero d={d} />
      {d.radiants && <Breakdown b={d.radiants} />}
      <Recent items={d.recent} />
      <Awards awards={d.awards} left={d.peer_awards_left} onChange={onAward} />
      <Ladder step={d.rank.step} />
      <ReputationSettingsSection me={d.user_id} />
    </div>
  );
}
