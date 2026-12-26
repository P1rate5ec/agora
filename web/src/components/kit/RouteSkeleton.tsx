"use client";
import { usePathname } from "next/navigation";
import { Skeleton, SkeletonGroup, SkeletonShape } from "./Skeleton";

const under = (p: string, href: string) => p === href || p.startsWith(`${href}/`);

/** The loading placeholder shaped like the route's real content (S17): feed rows on Home, cards on Discover, list rows
 * on Requests / Chats / Alerts / Search, a profile head on profiles, fields on settings and forms. The shell shows it on
 * first paint (inside the real top bar and nav) and route loading.tsx files reuse it, so nothing jumps. */
export function RouteSkeleton({ pathname: given, label = "Loading" }: { pathname?: string; label?: string }) {
  const current = usePathname() ?? "";
  const p = given ?? current;
  if (under(p, "/home")) return <Skeleton variant="post" count={3} label={label} />;
  if (under(p, "/questions")) return <Skeleton variant="post" count={3} lines={2} size={32} label={label} />;
  if (under(p, "/discover")) return <Skeleton variant="card" count={2} lines={4} label={label} />;
  if (["/requests", "/chats", "/notifications", "/search", "/groups"].some((h) => under(p, h))) {
    return <Skeleton variant="row" count={7} lines={1} size={48} label={label} />;
  }
  if (["/settings", "/account-status", "/profile/avatar", "/connect-ai"].some((h) => under(p, h))) {
    return <Skeleton variant="field" count={5} label={label} />;
  }
  if (under(p, "/profile")) {
    return (
      <SkeletonGroup label={label} className="kit-sk-profile">
        <SkeletonShape variant="block" height={96} />
        <SkeletonShape variant="avatar" width={88} height={88} className="kit-sk-face" />
        <div className="kit-sk-lines"><SkeletonShape width={200} height={28} /><SkeletonShape width={140} /></div>
        <div className="kit-sk-lines"><SkeletonShape width="92%" /><SkeletonShape width="84%" /><SkeletonShape width="58%" /></div>
      </SkeletonGroup>
    );
  }
  return <Skeleton variant="card" count={3} label={label} />;
}
