"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import {
  clearSession, devSession, getServerSessionState, getSession, getSessionState, setSession, subscribeSession, type Session,
} from "./session";
import { config } from "@/lib/config";
import { buildAuthorizeUrl, logoutUrl } from "./oidc";
import { startAutoRefresh } from "./tokens";
import { mockSignedOut } from "./mockSwitch";

interface AuthState {
  session: Session | null;
  ready: boolean;
  /** The session ended while the page was open; a "sign in again" prompt is showing. */
  expired: boolean;
  signInDev: (userId: string) => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

/** Are browser notifications allowed here at all? (Then, and only then, their code is loaded.) */
const pushHere = () => typeof window !== "undefined" && "serviceWorker" in navigator && "Notification" in window && Notification.permission === "granted";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // Subscribe to the session store, so a refresh, an expiry or a sign-out anywhere updates every screen (audit H7).
  // While expired the store keeps the ended session (without tokens) so screens, and any unsaved form input, stay
  // mounted under the prompt instead of being torn down by the signed-out redirect. Requests then fail with 401.
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    // Mock mode without dev auth still needs a session so screens render: sign in as the fixture user, unless this
    // tab asked to see the signed-out screens (`?mock=signedout`, mock mode only: see ./mockSwitch).
    const stayOut = mockSignedOut();
    if (!getSession() && config.mock && !config.devAuth && !stayOut) setSession(devSession("u_ada:moderator"));
    // eslint-disable-next-line react-hooks/set-state-in-effect -- browser storage is only readable after mount
    setReady(true);
    return startAutoRefresh();
  }, []);

  const memberId = expired ? null : session?.userId ?? null;
  useEffect(() => {
    if (memberId && pushHere()) void import("@/lib/api/notifyprefs").then((m) => m.refreshBrowserPush(memberId)).catch(() => undefined);
  }, [memberId]);

  const signInDev = useCallback((userId: string) => setSession(devSession(userId)), []);

  const signOut = useCallback(() => {
    const idToken = session?.idToken;
    const wasOidc = session?.kind === "oidc";
    const leave = () => {
      clearSession();
      if (wasOidc) window.location.assign(logoutUrl(idToken));
    };
    // With browser notifications on, this browser first stops getting them: it needs the sign-in that is about to end.
    if (session && pushHere()) void import("@/lib/api/notifyprefs").then((m) => m.silenceBrowserPush(session.userId)).catch(() => undefined).finally(leave);
    else leave();
  }, [session]);

  const value = useMemo(() => ({ session, ready, expired, signInDev, signOut }), [session, ready, expired, signInDev, signOut]);
  return (
    <AuthContext.Provider value={value}>
      {children}
      {ready && expired && <SessionExpired kind={session?.kind ?? "oidc"} />}
    </AuthContext.Provider>
  );
}

/** Non-destructive prompt: the page stays as it is underneath, so the member can copy unsaved text first. The
 * return path was saved when the session ended. */
function SessionExpired({ kind }: { kind: Session["kind"] }) {
  const [busy, setBusy] = useState(false);
  async function again() {
    setBusy(true);
    try {
      // Keycloak usually still has its SSO session: this comes straight back without asking for a password.
      if (kind === "oidc" && !config.devAuth) return window.location.assign(await buildAuthorizeUrl());
    } catch {
      // fall through to the sign-in page
    }
    // Signed out for real now: AppShell sends the member to /signin (the return path is saved).
    clearSession();
  }
  return (
    <div role="alertdialog" aria-modal="false" aria-labelledby="session-expired-title" className="card stack session-expired"
      style={{ position: "fixed", right: "1rem", bottom: "1rem", zIndex: 1000, maxWidth: "24rem" }}>
      <h2 id="session-expired-title">Your session has ended</h2>
      <p>Sign in again to continue. Anything you typed is still on this page: copy it first if you want to keep it.</p>
      <div className="row">
        <button className="btn btn-primary" type="button" onClick={again} disabled={busy}>Sign in again</button>
      </div>
    </div>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
