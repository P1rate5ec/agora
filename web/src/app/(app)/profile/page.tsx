"use client";
import { useState } from "react";
import Link from "next/link";
import { feed, integrations, profile } from "@/lib/api";
import type { Profile } from "@/lib/api/profile";
import { useApi, useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { ErrorState, useTopBarTitle } from "@/components/kit";
import { ProfileSkeleton, ProfileView, type EditSection } from "@/components/ProfileView";
import { ProfileEditor } from "@/components/ProfileEditor";
import { RankBadge } from "@/components/Reputation";
import { UnverifiedImportCard } from "@/components/UnverifiedImport";
import { WhenEnabled } from "@/components/WhenEnabled";

export default function MyProfilePage() {
  const p = useQuery(["profile", "me"], () => profile.me());
  const works = useApi(() => (p.data ? integrations.myWorks() : Promise.resolve([])), [p.data?.user_id],
    p.data ? { key: ["works", "me"] } : {});
  const posts = useQuery(["feed", "home", 40], () => feed.home(40));
  const [editing, setEditing] = useState<EditSection | true | false>(false);
  useTopBarTitle(editing ? "Edit profile" : "Profile");

  if (p.error) return <ErrorState message={p.error} onRetry={p.reload} />;
  if (!p.data) return <ProfileSkeleton />;
  const prof = p.data;
  if (editing) {
    return (
      <ProfileEditor initial={prof} focus={editing === true ? undefined : editing} onCancel={() => setEditing(false)}
        onSaved={(np: Profile) => { p.setData(np); invalidate(["account", "me"]); setEditing(false); window.scrollTo({ top: 0 }); }} />
    );
  }
  return (
    <>
      <ProfileView p={prof} own onEdit={(s) => setEditing(s)} works={works.loading ? undefined : works.data ?? []}
        posts={posts.error ? [] : posts.data?.filter((s) => s.author?.user_id === prof.user_id)}
        actions={<div className="pv-btns">
          <button type="button" className="btn btn-primary" onClick={() => setEditing(true)}>Edit profile</button>
          <Link className="btn" href="/profile/avatar">Edit avatar</Link>
        </div>} />
      <div className="pv-extras">
        <UnverifiedImportCard />
        <WhenEnabled module="reputation"><RankBadge userId={prof.user_id} own /></WhenEnabled>
      </div>
    </>
  );
}
