"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { integrations, profile } from "@/lib/api";
import { useApi, useQuery } from "@/lib/useApi";
import { ErrorState, useTopBarTitle } from "@/components/kit";
import { ProfileSkeleton, ProfileView } from "@/components/ProfileView";
import { RankBadge } from "@/components/Reputation";
import { WhenEnabled } from "@/components/WhenEnabled";

/** Your own profile. Editing has its own route (/profile/edit); the papers import lives in Settings > Papers (M12). */
export default function MyProfilePage() {
  const router = useRouter();
  const p = useQuery(["profile", "me"], () => profile.me());
  const works = useApi(() => (p.data ? integrations.myWorks() : Promise.resolve([])), [p.data?.user_id],
    p.data ? { key: ["works", "me"] } : {});
  useTopBarTitle("Profile");

  if (p.error) return <ErrorState message={p.error} onRetry={p.reload} />;
  if (!p.data) return <ProfileSkeleton />;
  const prof = p.data;
  return (
    <>
      <ProfileView p={prof} own posts onEdit={(s) => router.push(`/profile/edit?section=${s}`)}
        works={works.loading ? undefined : works.data ?? []}
        actions={<div className="pv-btns">
          <Link className="btn btn-primary" href="/profile/edit">Edit profile</Link>
          <Link className="btn" href="/profile/avatar">Edit avatar</Link>
        </div>} />
      <WhenEnabled module="reputation"><div className="pv-extras"><RankBadge userId={prof.user_id} own /></div></WhenEnabled>
    </>
  );
}
