"use client";
import { useState } from "react";
import { feed } from "@/lib/api/feed";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { toast } from "../kit";

/** Follow / Following on someone else's profile. State from GET /feed/follow/{id}; the tap flips at once and rolls
 * back, saying why, if the server refuses. Unfollow offers Undo. Hidden until the state is known (no flicker). */
export function FollowButton({ userId, name }: { userId: string; name: string }) {
  const state = useQuery(["feed", "follow", userId], () => feed.followState(userId));
  const [local, setLocal] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  if (state.error || !state.data) return null;
  const following = local ?? state.data.following;

  async function set(next: boolean, quiet = false) {
    setLocal(next);
    setBusy(true);
    try {
      await (next ? feed.follow(userId) : feed.unfollow(userId));
      state.setData({ user_id: userId, following: next });
      invalidate(["feed", "following"]);
      if (!next && !quiet) toast.undo(`You unfollowed ${name}.`, () => void set(true, true));
    } catch (e) {
      setLocal(!next);
      toast({ message: e instanceof Error ? e.message : "That didn't work. Try again.", tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <button type="button" className={`btn${following ? " pv-following" : ""}`} aria-pressed={following} disabled={busy}
      onClick={() => void set(!following)}>
      {following ? "Following" : "Follow"}
    </button>
  );
}
