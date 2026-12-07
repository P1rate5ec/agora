"use client";
import { getSession } from "@/lib/auth/session";
import { featuresApi, type FeatureSet } from "@/lib/api/features";
import { useApi, type ApiState } from "@/lib/useApi";

/** GET /v1/features for the signed-in member (refetched when the member changes). Works outside AuthProvider too
 * (screens rendered on their own in tests): it reads the stored session. */
export function useFeatures(): ApiState<FeatureSet> {
  const userId = getSession()?.userId;
  return useApi(() => featuresApi.get(), [userId]);
}
