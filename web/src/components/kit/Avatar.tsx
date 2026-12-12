"use client";
import { useState } from "react";
import { MemberAvatar } from "../avatar/MemberAvatar";

export type AvatarSize = "xs" | "sm" | "md" | "lg" | "xl";
export type AvatarKind = "person" | "group" | "agent";
const PX: Record<AvatarSize, number> = { xs: 24, sm: 32, md: 40, lg: 56, xl: 88 };

/** Initials from a display name: first letters of the first two words that start with a letter ("Ada Okafor" -> AO). */
export function initialsOf(name: string): string {
  return name.split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
}

/** The one avatar (S4). `kind`: "person" = circle (default), "group" = rounded square (groups, communities), "agent" =
 * circle with the agent ring (AI agents). With `userId` it shows the member's picture or builder avatar as the viewer
 * may see it, with a skeleton disc until it has loaded (never initials that a photo then replaces); with `src` an
 * image (skeleton until loaded); else the initials of `name`. `ring` draws the sunset ring (new activity), `status` a
 * dot. Decorative by default (the name is written next to it); pass `labelled` when it stands alone. */
export function Avatar({ name, userId, src, size = "md", kind, shape, ring = false, status, labelled = false, className }: {
  name: string; userId?: string | null; src?: string | null; size?: AvatarSize; kind?: AvatarKind;
  /** @deprecated use kind="group" */ shape?: "round" | "square"; ring?: boolean;
  status?: "online" | "away"; labelled?: boolean; className?: string;
}) {
  const k: AvatarKind = kind ?? (shape === "square" ? "group" : "person");
  const initials = initialsOf(name);
  const px = PX[size];
  const cls = `kit-avatar kit-avatar-${size} kit-avatar-${k}${k === "group" ? " kit-avatar-square" : ""}${ring ? " kit-avatar-ring" : ""}${className ? ` ${className}` : ""}`;
  return (
    <span className={cls} style={{ ["--av" as string]: `${px}px` }} role={labelled ? "img" : undefined}
      aria-label={labelled ? name : undefined} aria-hidden={labelled ? undefined : true} data-kind={k}>
      {userId && k !== "group" ? <MemberAvatar userId={userId} initials={initials} />
        : src ? <ImgAvatar src={src} px={px} />
          : <span className="avatar" data-avatar="initials">{initials || (k === "agent" ? "AI" : "?")}</span>}
      {status && <span className={`kit-avatar-status is-${status}`} />}
    </span>
  );
}

function ImgAvatar({ src, px }: { src: string; px: number }) {
  const [loaded, setLoaded] = useState<string | null>(null);
  return (
    <span className={`avatar avatar-art${loaded === src ? "" : " avatar-loading"}`} data-avatar="photo">
      {/* eslint-disable-next-line @next/next/no-img-element -- member pictures are blob: or same-origin URLs */}
      <img src={src} alt="" width={px} height={px} onLoad={() => setLoaded(src)} className={loaded === src ? "is-loaded" : undefined} />
    </span>
  );
}
