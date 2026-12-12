"use client";
import { useRef, useState } from "react";
import { feed } from "@/lib/api/feed";
import type { FeedState, FeedStatus } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { toast } from "@/components/kit";

export type Toggle = "like" | "repost" | "bookmark";
const FIELD: Record<Toggle, { on: "favourited" | "reblogged" | "bookmarked"; count?: "favourites" | "reblogs" }> = {
  like: { on: "favourited", count: "favourites" },
  repost: { on: "reblogged", count: "reblogs" },
  bookmark: { on: "bookmarked" },
};

/** A post's own state with optimistic like / repost / save: the change shows at once and is put back, with an error
 * toast, if the server refuses. Each action is separate, so liking and saving in quick succession both go through.
 * A reloaded list brings fresh counts and state from the server. */
export function usePostState(initial: FeedStatus) {
  const t = useT();
  const [s, setS] = useState<FeedStatus>(initial);
  const [pending, setPending] = useState<Set<Toggle>>(new Set());
  const [seen, setSeen] = useState(initial);
  if (seen !== initial) {
    setSeen(initial);
    setS(initial);
  }
  const busy = useRef(new Set<Toggle>());

  /** Sets one action to `on`. Resolves true when the server agreed. */
  async function set(kind: Toggle, on: boolean): Promise<boolean> {
    if (busy.current.has(kind)) return false;
    busy.current.add(kind);
    const f = FIELD[kind];
    let was = { on: false, count: 0 };
    setS((x) => {
      was = { on: !!x[f.on], count: f.count ? (x[f.count] ?? 0) : 0 };
      if (was.on === on) return x;
      return { ...x, [f.on]: on, ...(f.count ? { [f.count]: Math.max(0, (x[f.count] ?? 0) + (on ? 1 : -1)) } : {}) };
    });
    setPending((p) => new Set(p).add(kind));
    try {
      const call = kind === "like" ? feed.like : kind === "repost" ? feed.repost : feed.bookmark;
      const st: FeedState = await call(initial.id, on);
      setS((x) => ({ ...x, [f.on]: st[f.on], ...(f.count ? { [f.count]: st[f.count] } : {}) }));
      return true;
    } catch (e) {
      setS((x) => ({ ...x, [f.on]: was.on, ...(f.count ? { [f.count]: was.count } : {}) }));
      toast({ message: `${t(`post.failed.${kind}`)} ${e instanceof Error ? e.message : ""}`.trim(), tone: "error" });
      return false;
    } finally {
      busy.current.delete(kind);
      setPending((p) => { const n = new Set(p); n.delete(kind); return n; });
    }
  }

  return { s, setS, pending, set };
}

/** Short relative time for the card header ("now", "5m", "3h", "6d", then a date). */
export function shortAgo(iso: string, now = Date.now()): string {
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}d`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
