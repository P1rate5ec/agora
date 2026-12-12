"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { profile, type Profile } from "@/lib/api/profile";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { ErrorState, Skeleton } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { ProfileEditor } from "@/components/ProfileEditor";
import type { EditSection } from "@/components/ProfileView";

const SECTIONS: EditSection[] = ["basics", "research", "intent", "questions", "availability"];

/** The profile editor as its own route (M21): a ‹ back to Profile, and Cancel/Save in a bar that never overlaps. */
export default function EditProfilePage() {
  const router = useRouter();
  const p = useQuery(["profile", "me"], () => profile.me());
  const [focus] = useState<EditSection | undefined>(() => {
    if (typeof window === "undefined") return undefined;
    const s = new URLSearchParams(window.location.search).get("section");
    return SECTIONS.find((x) => x === s);
  });
  const done = () => router.push("/profile");
  return (
    <>
      <PageHeader title="Edit profile" subtitle="Under each part, choose who can see it." back={{ href: "/profile", label: "Profile" }} />
      {p.error ? <ErrorState message={p.error} onRetry={p.reload} />
        : !p.data ? <Skeleton variant="field" count={5} />
          : <ProfileEditor initial={p.data} focus={focus} onCancel={done}
              onSaved={(np: Profile) => { p.setData(np); invalidate(["account", "me"]); done(); }} />}
    </>
  );
}
