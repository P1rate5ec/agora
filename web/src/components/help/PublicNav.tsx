"use client";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { getServerSessionState, getSessionState, subscribeSession } from "@/lib/auth/session";

/** The public pages' header links. A signed-in member is offered the way back into Agora, never "Sign in" (M55). */
export function PublicNav() {
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const signedIn = !!session && !expired;
  return (
    <nav aria-label="Help">
      <Link href="/help">Help</Link>
      <Link href="/status" className="hide-sm">Status</Link>
      {signedIn ? <Link href="/home" className="btn btn-sm">Back to Agora</Link> : <Link href="/signin" className="btn btn-sm">Sign in</Link>}
    </nav>
  );
}

/** "← Agora" for visitors; "← Home" for a signed-in member (unless the page names its own parent). */
export function PublicBack({ href, label }: { href: string; label: string }) {
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const home = href === "/" && !!session && !expired;
  return <Link href={home ? "/home" : href} className="pub-back"><span aria-hidden="true">‹</span> {home ? "Home" : label}</Link>;
}
