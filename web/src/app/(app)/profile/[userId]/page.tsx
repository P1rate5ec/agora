"use client";
import { useParams } from "next/navigation";
import Link from "next/link";
import { integrations, profile } from "@/lib/api";
import { account } from "@/lib/api/account";
import { useQuery } from "@/lib/useApi";
import { EmptyState, ErrorState, useTopBarTitle } from "@/components/kit";
import { ProfileSkeleton, ProfileView } from "@/components/ProfileView";
import { ProfileActions } from "@/components/profile/ProfileActions";
import { ProfileAssists } from "@/components/Wave2Cards";
import { RankBadge } from "@/components/Reputation";
import { WhenEnabled } from "@/components/WhenEnabled";
import { IntroFromProfile } from "@/components/business/IntroFromProfile";

export default function UserProfilePage() {
  const { userId } = useParams<{ userId: string }>();
  const p = useQuery(["profile", userId], () => profile.get(userId));
  const works = useQuery(["works", userId], () => integrations.worksFor(userId));
  const me = useQuery(["account", "me"], () => account.me());
  useTopBarTitle(p.data?.display_name ?? "Profile");

  if (p.error) {
    // Gone or hidden is not a failure to retry: say so plainly and offer a way on (no hint which of the two it is).
    if (/not found/i.test(p.error)) {
      return <EmptyState glyph="person" title="Profile not available" text="This profile does not exist, or is not visible to you."
        actions={[{ label: "Find people", href: "/discover" }]} />;
    }
    return <ErrorState message={p.error} onRetry={p.reload} />;
  }
  if (!p.data) return <ProfileSkeleton />;
  const prof = p.data;
  const own = me.data?.user_id === prof.user_id;
  return (
    <>
      <ProfileView p={prof} own={false} posts works={works.error ? [] : works.data}
        actions={own ? (  // your own profile: no Connect/Block/Report (review #19)
          <div className="pv-btns"><Link className="btn btn-primary" href="/profile/edit">Edit profile</Link></div>
        ) : me.data && <ProfileActions userId={prof.user_id} name={prof.display_name} />} />
      <div className="pv-extras">
        <WhenEnabled module="reputation"><RankBadge userId={prof.user_id} own={own} /></WhenEnabled>
        <WhenEnabled module="assists"><ProfileAssists userId={prof.user_id} /></WhenEnabled>
        <WhenEnabled module="business">{!own && <IntroFromProfile userId={prof.user_id} />}</WhenEnabled>
      </div>
    </>
  );
}
