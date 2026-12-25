"use client";
import { useEffect, useState, useSyncExternalStore } from "react";
import { getServerSessionState, getSessionState, subscribeSession } from "@/lib/auth/session";
import { linkStart } from "@/lib/feed/linkReturn";
import { AgoraMark } from "@/components/AgoraMark";
import { Landing } from "./Landing";
import { LEAVING_ATTR } from "./landingBoot";
import "@/styles/entry.css";

/**
 * The landing page for signed-out visitors, rendered on the server; signed-in members go to /home. The feed-link callback
 * also lands here with `?feed=linked` or `?feed=error&reason=...`: that result is shown where the member started. Reads the session
 * store directly (not useAuth), so it also works outside AuthProvider.
 */
export function LandingGate() {
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const [toSettings, setToSettings] = useState(false);
  const signedIn = !!session && !expired;

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const feed = q.get("feed");
    if (feed === "linked" || feed === "error") {
      const next = new URLSearchParams({ feed });
      const reason = q.get("reason");
      if (feed === "error" && reason) next.set("reason", reason.slice(0, 40));
      window.location.replace(`${linkStart()}?${next}`);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time decision after mount
      setToSettings(true);
    } else if (signedIn) window.location.replace("/home");
    else document.documentElement.removeAttribute(LEAVING_ATTR); // a stored session that is over
  }, [signedIn]);

  if (toSettings || signedIn) return <Leaving />;
  return (
    <>
      <div className="landing-leaving"><Leaving /></div>
      <div className="landing-page"><Landing /></div>
    </>
  );
}

function Leaving() {
  return (
    <div className="centered" role="status" aria-label="Loading">
      <AgoraMark size={56} title="" className="entry-mark" />
    </div>
  );
}
