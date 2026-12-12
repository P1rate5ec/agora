"use client";
import { useMemberAvatar, usePhotoUrl } from "@/lib/members";
import { AvatarArt } from "./AvatarArt";

/** A member's avatar as the viewer may see it: their uploaded picture, else their builder avatar, else initials
 * while it loads (or when it is hidden from this viewer). Decorative: the name is always written next to it. */
export function MemberAvatar({ userId, initials, large }: { userId: string; initials: string; large?: boolean }) {
  const a = useMemberAvatar(userId);
  const photo = usePhotoUrl(a?.mode === "photo" ? a.photo_url : null);
  const cls = `avatar${large ? " avatar-lg" : ""}${a ? " avatar-art" : ""}`;
  const size = large ? 72 : 40;
  return (
    <span className={cls} aria-hidden="true">
      {/* eslint-disable-next-line @next/next/no-img-element -- a blob: URL fetched with the Agora token, not a remote image */}
      {photo ? <img src={photo} alt="" width={size} height={size} />
        : a ? <AvatarArt spec={a.spec} size={size} />
          : initials || "?"}
    </span>
  );
}
