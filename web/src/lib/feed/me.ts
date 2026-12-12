"use client";
import { useSyncExternalStore } from "react";
import { getSessionState, getServerSessionState, subscribeSession } from "@/lib/auth/session";

/** The signed-in member's id (null when signed out or while server rendering), for the composer's own avatar. Reads
 * the session store directly, so feed components also work outside the AuthProvider (tests, previews). */
export function useMyUserId(): string | null {
  return useSyncExternalStore(subscribeSession, () => getSessionState().session?.userId ?? null,
    () => getServerSessionState().session?.userId ?? null);
}
