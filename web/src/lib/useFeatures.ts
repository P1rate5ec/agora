"use client";
import { useRef, useSyncExternalStore } from "react";
import { getServerSessionState, getSessionState, subscribeSession } from "@/lib/auth/session";
import { featuresApi, type FeatureSet } from "@/lib/api/features";
import { useApi, type ApiState } from "@/lib/useApi";

/** GET /v1/features for the signed-in member (refetched when the member changes). Works outside AuthProvider too
 * (screens rendered on their own in tests): it reads the stored session.
 *
 * Review R3: keyed on the member of the session state, which keeps the user id of a session that ended, so a
 * session expiry does not refetch (a refetch would answer 401 and switch every module off, unmounting module pages,
 * and any unsaved input, under the "session ended" prompt). If a later fetch for the same member fails (401 while
 * expired, a network error), the last feature set that member had is kept. */
export function useFeatures(): ApiState<FeatureSet> {
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const userId = session?.userId;
  const live = useApi(() => featuresApi.get(), [userId]);
  const last = useRef<{ userId: string | undefined; data: FeatureSet } | null>(null);
  if (live.data && !expired) last.current = { userId, data: live.data };
  const kept = last.current && last.current.userId === userId ? last.current.data : undefined;
  if (kept && (expired || live.error) && (live.error || !live.data)) {
    return { ...live, data: kept, error: null, loading: false, isPending: false };
  }
  return live;
}
