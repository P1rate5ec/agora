"use client";
import { useState } from "react";
import { useMemberAvatarState, usePhotoUrlState } from "@/lib/members";
import { AvatarArt } from "./AvatarArt";

/** A member's avatar as the viewer may see it: their uploaded picture, else their builder avatar, else initials (only
 * when they have no visible avatar). While the answer or the picture is still loading it shows a skeleton disc, never
 * initials that a photo then replaces (S4). Decorative: the name is always written next to it. */
export function MemberAvatar({ userId, initials, large }: { userId: string; initials: string; large?: boolean }) {
  const a = useMemberAvatarState(userId);
  const photo = usePhotoUrlState(a?.mode === "photo" ? a.photo_url : null);
  const [loaded, setLoaded] = useState<string | null>(null);
  const size = large ? 72 : 40;
  const pending = a === undefined || (a?.mode === "photo" && photo === undefined);
  const base = `avatar${large ? " avatar-lg" : ""}`;
  if (pending) return <span className={`${base} avatar-art avatar-loading`} aria-hidden="true" data-avatar="loading" />;
  if (photo) {
    return (
      <span className={`${base} avatar-art${loaded === photo ? "" : " avatar-loading"}`} aria-hidden="true" data-avatar="photo">
        {/* eslint-disable-next-line @next/next/no-img-element -- a blob: URL fetched with the Agora token, not a remote image */}
        <img src={photo} alt="" width={size} height={size} onLoad={() => setLoaded(photo)} className={loaded === photo ? "is-loaded" : undefined} />
      </span>
    );
  }
  if (a?.spec) return <span className={`${base} avatar-art`} aria-hidden="true" data-avatar="art"><AvatarArt spec={a.spec} size={size} /></span>;
  return <span className={base} aria-hidden="true" data-avatar="initials">{initials || "?"}</span>;
}
