"use client";
import { MemberAvatar } from "../avatar/MemberAvatar";

export type AvatarSize = "xs" | "sm" | "md" | "lg" | "xl";
const PX: Record<AvatarSize, number> = { xs: 24, sm: 32, md: 40, lg: 56, xl: 88 };

/** Initials from a display name: first letters of the first two words that start with a letter ("Ada Okafor" -> AO). */
export function initialsOf(name: string): string {
  return name.split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
}

/** Circular avatar (`shape="square"`: a rounded tile, for groups and communities). With `userId` it shows the member's picture or builder avatar as the viewer may see it; with `src`
 * an image; else the initials of `name`. `ring` draws a sunset ring (e.g. new activity), `status` a small dot.
 * Decorative by default (the name is written next to it); pass `labelled` when it stands alone. */
export function Avatar({ name, userId, src, size = "md", shape = "round", ring = false, status, labelled = false, className }: {
  name: string; userId?: string | null; src?: string | null; size?: AvatarSize; shape?: "round" | "square"; ring?: boolean;
  status?: "online" | "away"; labelled?: boolean; className?: string;
}) {
  const initials = initialsOf(name);
  const px = PX[size];
  const cls = `kit-avatar kit-avatar-${size}${shape === "square" ? " kit-avatar-square" : ""}${ring ? " kit-avatar-ring" : ""}${className ? ` ${className}` : ""}`;
  return (
    <span className={cls} style={{ ["--av" as string]: `${px}px` }} role={labelled ? "img" : undefined}
      aria-label={labelled ? name : undefined} aria-hidden={labelled ? undefined : true}>
      {userId ? <MemberAvatar userId={userId} initials={initials} />
        // eslint-disable-next-line @next/next/no-img-element -- member pictures are blob: or same-origin URLs
        : src ? <img className="avatar" src={src} alt="" width={px} height={px} />
          : <span className="avatar">{initials || "?"}</span>}
      {status && <span className={`kit-avatar-status is-${status}`} />}
    </span>
  );
}
